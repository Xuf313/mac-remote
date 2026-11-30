#import <CoreMedia/CoreMedia.h>
#import <QuartzCore/QuartzCore.h>
#import <Foundation/Foundation.h>
#import <ScreenCaptureKit/ScreenCaptureKit.h>
#import <VideoToolbox/VideoToolbox.h>
#include <arpa/inet.h>
#include <stdio.h>

static dispatch_queue_t encodeQueue;
static VTCompressionSessionRef compressionSession;
static CVPixelBufferRef lastPixelBuffer;
static BOOL keyFrameRequested = YES;
static int frameRate = 60;
static int targetFrameRate = 60;
static CFTimeInterval lastEncodeTime = 0;
static NSObject *outputLock;
static SCStream *captureStream;

static void writeChunk(BOOL keyFrame, NSData *payload) {
    @synchronized (outputLock) {
        uint32_t length = htonl((uint32_t)payload.length + 1);
        uint8_t flag = keyFrame ? 1 : 0;
        fwrite(&length, sizeof length, 1, stdout);
        fwrite(&flag, 1, 1, stdout);
        fwrite(payload.bytes, 1, payload.length, stdout);
        fflush(stdout);
    }
}

static void encodedFrame(void *outputReference, void *sourceReference, OSStatus status, VTEncodeInfoFlags flags, CMSampleBufferRef sampleBuffer) {
    if (status != noErr || sampleBuffer == NULL || !CMSampleBufferDataIsReady(sampleBuffer)) {
        return;
    }
    BOOL keyFrame = YES;
    CFArrayRef attachments = CMSampleBufferGetSampleAttachmentsArray(sampleBuffer, false);
    if (attachments != NULL && CFArrayGetCount(attachments) > 0) {
        CFDictionaryRef attachment = CFArrayGetValueAtIndex(attachments, 0);
        keyFrame = !CFDictionaryContainsKey(attachment, kCMSampleAttachmentKey_NotSync);
    }

    static const uint8_t startCode[4] = {0, 0, 0, 1};
    NSMutableData *payload = [NSMutableData data];
    CMFormatDescriptionRef format = CMSampleBufferGetFormatDescription(sampleBuffer);
    size_t parameterSetCount = 0;
    int lengthFieldSize = 4;
    CMVideoFormatDescriptionGetH264ParameterSetAtIndex(format, 0, NULL, NULL, &parameterSetCount, &lengthFieldSize);
    if (keyFrame) {
        for (size_t index = 0; index < parameterSetCount; index++) {
            const uint8_t *parameterSet = NULL;
            size_t parameterSetSize = 0;
            if (CMVideoFormatDescriptionGetH264ParameterSetAtIndex(format, index, &parameterSet, &parameterSetSize, NULL, NULL) == noErr) {
                [payload appendBytes:startCode length:sizeof startCode];
                [payload appendBytes:parameterSet length:parameterSetSize];
            }
        }
    }

    CMBlockBufferRef block = CMSampleBufferGetDataBuffer(sampleBuffer);
    size_t totalLength = CMBlockBufferGetDataLength(block);
    NSMutableData *encoded = [NSMutableData dataWithLength:totalLength];
    if (CMBlockBufferCopyDataBytes(block, 0, totalLength, encoded.mutableBytes) != kCMBlockBufferNoErr) {
        return;
    }
    const uint8_t *bytes = encoded.bytes;
    size_t offset = 0;
    while (offset + (size_t)lengthFieldSize <= totalLength) {
        uint32_t unitLength = 0;
        for (int position = 0; position < lengthFieldSize; position++) {
            unitLength = (unitLength << 8) | bytes[offset + position];
        }
        offset += lengthFieldSize;
        if (offset + unitLength > totalLength) {
            break;
        }
        [payload appendBytes:startCode length:sizeof startCode];
        [payload appendBytes:bytes + offset length:unitLength];
        offset += unitLength;
    }
    writeChunk(keyFrame, payload);
}

static void setBitRate(int bitRate) {
    VTSessionSetProperty(compressionSession, kVTCompressionPropertyKey_AverageBitRate, (__bridge CFNumberRef)@(bitRate));
    NSArray *limits = @[@(bitRate / 8 / 4), @0.25];
    VTSessionSetProperty(compressionSession, kVTCompressionPropertyKey_DataRateLimits, (__bridge CFArrayRef)limits);
}

static void encodePixelBuffer(CVPixelBufferRef pixelBuffer) {
    lastEncodeTime = CACurrentMediaTime();
    NSDictionary *options = keyFrameRequested ? @{(__bridge NSString *)kVTEncodeFrameOptionKey_ForceKeyFrame: @YES} : nil;
    keyFrameRequested = NO;
    CMTime timestamp = CMClockGetTime(CMClockGetHostTimeClock());
    VTCompressionSessionEncodeFrame(compressionSession, pixelBuffer, timestamp, kCMTimeInvalid, (__bridge CFDictionaryRef)options, NULL, NULL);
}

static BOOL createCompressionSession(int width, int height, int bitRate) {
    NSDictionary *lowLatency = @{(__bridge NSString *)kVTVideoEncoderSpecification_EnableLowLatencyRateControl: @YES};
    OSStatus status = VTCompressionSessionCreate(NULL, width, height, kCMVideoCodecType_H264, (__bridge CFDictionaryRef)lowLatency, NULL, NULL, encodedFrame, NULL, &compressionSession);
    if (status != noErr) {
        status = VTCompressionSessionCreate(NULL, width, height, kCMVideoCodecType_H264, NULL, NULL, NULL, encodedFrame, NULL, &compressionSession);
    }
    if (status != noErr) {
        fprintf(stderr, "screen-stream: cannot create the video encoder (%d)\n", (int)status);
        return NO;
    }
    VTSessionSetProperty(compressionSession, kVTCompressionPropertyKey_RealTime, kCFBooleanTrue);
    VTSessionSetProperty(compressionSession, kVTCompressionPropertyKey_AllowFrameReordering, kCFBooleanFalse);
    VTSessionSetProperty(compressionSession, kVTCompressionPropertyKey_ProfileLevel, kVTProfileLevel_H264_ConstrainedBaseline_AutoLevel);
    setBitRate(bitRate);
    VTSessionSetProperty(compressionSession, kVTCompressionPropertyKey_MaxFrameDelayCount, (__bridge CFNumberRef)@0);
    VTSessionSetProperty(compressionSession, kVTCompressionPropertyKey_ExpectedFrameRate, (__bridge CFNumberRef)@(frameRate));
    VTSessionSetProperty(compressionSession, kVTCompressionPropertyKey_MaxKeyFrameIntervalDuration, (__bridge CFNumberRef)@10);
    VTCompressionSessionPrepareToEncodeFrames(compressionSession);
    return YES;
}

@interface StreamOutput : NSObject <SCStreamOutput, SCStreamDelegate>
@end

@implementation StreamOutput

- (void)stream:(SCStream *)stream didOutputSampleBuffer:(CMSampleBufferRef)sampleBuffer ofType:(SCStreamOutputType)type {
    if (type != SCStreamOutputTypeScreen || !CMSampleBufferIsValid(sampleBuffer)) {
        return;
    }
    CFArrayRef attachments = CMSampleBufferGetSampleAttachmentsArray(sampleBuffer, false);
    if (attachments == NULL || CFArrayGetCount(attachments) == 0) {
        return;
    }
    NSDictionary *attachment = (__bridge NSDictionary *)CFArrayGetValueAtIndex(attachments, 0);
    if ([attachment[SCStreamFrameInfoStatus] integerValue] != SCFrameStatusComplete) {
        return;
    }
    CVPixelBufferRef pixelBuffer = CMSampleBufferGetImageBuffer(sampleBuffer);
    if (pixelBuffer == NULL) {
        return;
    }
    if (lastPixelBuffer != NULL) {
        CVPixelBufferRelease(lastPixelBuffer);
    }
    lastPixelBuffer = CVPixelBufferRetain(pixelBuffer);
    if (!keyFrameRequested && CACurrentMediaTime() - lastEncodeTime < 0.9 / targetFrameRate) {
        return;
    }
    encodePixelBuffer(pixelBuffer);
}

- (void)stream:(SCStream *)stream didStopWithError:(NSError *)error {
    fprintf(stderr, "screen-stream: capture stopped: %s\n", error.localizedDescription.UTF8String);
    exit(3);
}

@end

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        int maximumWidth = argc > 1 ? atoi(argv[1]) : 1280;
        frameRate = argc > 2 ? atoi(argv[2]) : 60;
        int bitRate = argc > 3 ? atoi(argv[3]) : 8000000;
        outputLock = [NSObject new];
        encodeQueue = dispatch_queue_create("screen-stream.encode", DISPATCH_QUEUE_SERIAL);
        static StreamOutput *streamOutput;
        streamOutput = [StreamOutput new];

        dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
            char line[64];
            while (fgets(line, sizeof line, stdin) != NULL) {
                int value = atoi(line + 1);
                if (line[0] == 'b' && value > 0) {
                    dispatch_async(encodeQueue, ^{
                        setBitRate(value);
                    });
                }
                if (line[0] == 'r' && value > 0) {
                    dispatch_async(encodeQueue, ^{
                        targetFrameRate = MIN(value, frameRate);
                    });
                }
                if (line[0] == 'k') {
                    dispatch_async(encodeQueue, ^{
                        keyFrameRequested = YES;
                        if (lastPixelBuffer != NULL) {
                            encodePixelBuffer(lastPixelBuffer);
                        }
                    });
                }
            }
            exit(0);
        });

        [SCShareableContent getShareableContentExcludingDesktopWindows:NO onScreenWindowsOnly:YES completionHandler:^(SCShareableContent *content, NSError *error) {
            if (error != nil || content == nil) {
                fprintf(stderr, "screen-stream: screen recording is not allowed: %s\n", error.localizedDescription.UTF8String);
                exit(2);
            }
            SCDisplay *display = content.displays.firstObject;
            for (SCDisplay *candidate in content.displays) {
                if (candidate.displayID == CGMainDisplayID()) {
                    display = candidate;
                }
            }
            if (display == nil) {
                fprintf(stderr, "screen-stream: no display found\n");
                exit(2);
            }
            double scale = MIN(1.0, (double)maximumWidth / display.width);
            int width = ((int)(display.width * scale)) & ~1;
            int height = ((int)(display.height * scale)) & ~1;
            if (!createCompressionSession(width, height, bitRate)) {
                exit(4);
            }
            SCStreamConfiguration *configuration = [SCStreamConfiguration new];
            configuration.width = width;
            configuration.height = height;
            configuration.minimumFrameInterval = CMTimeMake(1, frameRate);
            configuration.pixelFormat = kCVPixelFormatType_420YpCbCr8BiPlanarVideoRange;
            configuration.showsCursor = YES;
            configuration.queueDepth = 5;
            SCContentFilter *filter = [[SCContentFilter alloc] initWithDisplay:display excludingWindows:@[]];
            captureStream = [[SCStream alloc] initWithFilter:filter configuration:configuration delegate:streamOutput];
            NSError *outputError = nil;
            if (![captureStream addStreamOutput:streamOutput type:SCStreamOutputTypeScreen sampleHandlerQueue:encodeQueue error:&outputError]) {
                fprintf(stderr, "screen-stream: %s\n", outputError.localizedDescription.UTF8String);
                exit(3);
            }
            [captureStream startCaptureWithCompletionHandler:^(NSError *startError) {
                if (startError != nil) {
                    fprintf(stderr, "screen-stream: screen recording is not allowed: %s\n", startError.localizedDescription.UTF8String);
                    exit(2);
                }
                fprintf(stderr, "screen-stream: streaming %dx%d at %d fps\n", width, height, frameRate);
            }];
        }];
        dispatch_main();
    }
}
