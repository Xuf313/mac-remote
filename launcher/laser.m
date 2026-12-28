#import <Cocoa/Cocoa.h>
#include <stdio.h>

@interface LaserView : NSView
@property NSPoint spot;
@property BOOL shown;
@property BOOL spotlight;
@end

@implementation LaserView

- (BOOL)isFlipped {
    return YES;
}

- (void)drawRect:(NSRect)dirtyRect {
    [[NSColor clearColor] set];
    NSRectFill(self.bounds);
    if (!self.shown) {
        return;
    }
    NSSize size = self.bounds.size;
    NSPoint center = NSMakePoint(self.spot.x * size.width, self.spot.y * size.height);
    CGFloat shorterSide = MIN(size.width, size.height);
    if (self.spotlight) {
        CGFloat radius = shorterSide * 0.14;
        NSBezierPath *shade = [NSBezierPath bezierPathWithRect:self.bounds];
        [shade appendBezierPathWithOvalInRect:NSMakeRect(center.x - radius, center.y - radius, radius * 2, radius * 2)];
        shade.windingRule = NSWindingRuleEvenOdd;
        [[NSColor colorWithWhite:0 alpha:0.62] set];
        [shade fill];
        return;
    }
    CGFloat radius = MAX(9, shorterSide * 0.011);
    for (int ring = 4; ring >= 1; ring--) {
        CGFloat glow = radius * (1 + ring * 0.5);
        [[NSColor colorWithRed:1 green:0.1 blue:0.15 alpha:0.09] set];
        [[NSBezierPath bezierPathWithOvalInRect:NSMakeRect(center.x - glow, center.y - glow, glow * 2, glow * 2)] fill];
    }
    [[NSColor colorWithRed:1 green:0.16 blue:0.2 alpha:0.96] set];
    [[NSBezierPath bezierPathWithOvalInRect:NSMakeRect(center.x - radius, center.y - radius, radius * 2, radius * 2)] fill];
    CGFloat highlight = radius * 0.38;
    [[NSColor colorWithWhite:1 alpha:0.75] set];
    [[NSBezierPath bezierPathWithOvalInRect:NSMakeRect(center.x - highlight, center.y - highlight, highlight * 2, highlight * 2)] fill];
}

@end

static NSWindow *overlayWindow;
static LaserView *laserView;

static void fitToMainScreen(void) {
    NSScreen *screen = NSScreen.screens.firstObject;
    if (screen != nil) {
        [overlayWindow setFrame:screen.frame display:YES];
    }
}

static void handleCommand(NSString *line) {
    NSArray<NSString *> *parts = [line componentsSeparatedByCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
    NSString *command = parts.firstObject;
    if ([command isEqualToString:@"show"] && parts.count >= 3) {
        CGFloat x = MIN(MAX(parts[1].doubleValue, 0), 1);
        CGFloat y = MIN(MAX(parts[2].doubleValue, 0), 1);
        laserView.spot = NSMakePoint(x, y);
        laserView.shown = YES;
    } else if ([command isEqualToString:@"hide"]) {
        laserView.shown = NO;
    } else if ([command isEqualToString:@"spotlight"]) {
        laserView.spotlight = YES;
    } else if ([command isEqualToString:@"dot"]) {
        laserView.spotlight = NO;
    } else {
        return;
    }
    [overlayWindow orderFrontRegardless];
    laserView.needsDisplay = YES;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSApplication *application = [NSApplication sharedApplication];
        application.activationPolicy = NSApplicationActivationPolicyAccessory;
        NSRect frame = NSScreen.screens.firstObject ? NSScreen.screens.firstObject.frame : NSMakeRect(0, 0, 1440, 900);
        overlayWindow = [[NSWindow alloc] initWithContentRect:frame styleMask:NSWindowStyleMaskBorderless backing:NSBackingStoreBuffered defer:NO];
        overlayWindow.opaque = NO;
        overlayWindow.backgroundColor = NSColor.clearColor;
        overlayWindow.hasShadow = NO;
        overlayWindow.ignoresMouseEvents = YES;
        overlayWindow.level = CGShieldingWindowLevel();
        overlayWindow.collectionBehavior = NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorStationary | NSWindowCollectionBehaviorFullScreenAuxiliary | NSWindowCollectionBehaviorIgnoresCycle;
        laserView = [[LaserView alloc] initWithFrame:NSMakeRect(0, 0, frame.size.width, frame.size.height)];
        laserView.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
        overlayWindow.contentView = laserView;
        fitToMainScreen();
        [overlayWindow orderFrontRegardless];
        [NSNotificationCenter.defaultCenter addObserverForName:NSApplicationDidChangeScreenParametersNotification object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification *note) {
            fitToMainScreen();
        }];
        dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INTERACTIVE, 0), ^{
            char buffer[128];
            while (fgets(buffer, sizeof buffer, stdin) != NULL) {
                NSString *line = [@(buffer) stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
                dispatch_async(dispatch_get_main_queue(), ^{
                    handleCommand(line);
                });
            }
            exit(0);
        });
        [application run];
    }
    return 0;
}
