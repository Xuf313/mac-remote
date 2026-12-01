#import <ApplicationServices/ApplicationServices.h>
#import <Cocoa/Cocoa.h>
#import <CoreImage/CoreImage.h>
#include <fcntl.h>
#include <mach-o/dyld.h>
#include <signal.h>
#include <spawn.h>
#include <sys/wait.h>

extern char **environ;

static NSString *const ServiceLabel = @"com.mac-remote.server";
static NSString *const AccessibilitySettings = @"x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility";
static NSString *const ScreenRecordingSettings = @"x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture";
static const NSTimeInterval RestartDelaySeconds = 2;
static const NSTimeInterval QuitTimeoutSeconds = 3;
static const CGFloat CodeSize = 260;

static void bringToFront(void) {
    if (@available(macOS 14.0, *)) {
        [NSApp activate];
    } else {
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
        [NSApp activateIgnoringOtherApps:YES];
#pragma clang diagnostic pop
    }
}

static int moveAboveStandardDescriptors(int descriptor) {
    int moved = fcntl(descriptor, F_DUPFD_CLOEXEC, 20);
    close(descriptor);
    return moved;
}

@interface RemoteController : NSObject <NSMenuDelegate>
@property (strong) NSStatusItem *statusItem;
@property (copy) NSString *projectPath;
@property (copy) NSString *logPath;
@property (strong) NSDictionary *status;
@property (strong) dispatch_source_t exitSource;
@property (strong) dispatch_source_t terminateSource;
@property (strong) NSWindow *linkWindow;
@property (strong) NSPopUpButton *linkChooser;
@property (strong) NSImageView *codeView;
@property (strong) NSTextField *linkField;
@property pid_t serverProcess;
@property int commandDescriptor;
@property BOOL paused;
@property BOOL quitting;
@end

@implementation RemoteController

- (instancetype)initWithProjectPath:(NSString *)projectPath {
    self = [super init];
    if (self) {
        _projectPath = [projectPath copy];
        _logPath = [NSHomeDirectory() stringByAppendingPathComponent:@"Library/Logs/mac-remote.log"];
        _commandDescriptor = -1;
        _status = @{};
    }
    return self;
}

- (void)start {
    self.statusItem = [[NSStatusBar systemStatusBar] statusItemWithLength:NSSquareStatusItemLength];
    NSImage *icon = [NSImage imageWithSystemSymbolName:@"appletvremote.gen4.fill" accessibilityDescription:@"Mac Remote"];
    if (icon == nil) {
        icon = [NSImage imageWithSystemSymbolName:@"dot.radiowaves.left.and.right" accessibilityDescription:@"Mac Remote"];
    }
    if (icon != nil) {
        icon.template = YES;
        self.statusItem.button.image = icon;
    } else {
        self.statusItem.button.title = @"MR";
    }
    NSMenu *menu = [NSMenu new];
    menu.delegate = self;
    menu.autoenablesItems = NO;
    self.statusItem.menu = menu;

    signal(SIGTERM, SIG_IGN);
    self.terminateSource = dispatch_source_create(DISPATCH_SOURCE_TYPE_SIGNAL, SIGTERM, 0, dispatch_get_main_queue());
    __weak RemoteController *weakSelf = self;
    dispatch_source_set_event_handler(self.terminateSource, ^{
        [weakSelf shutDown];
    });
    dispatch_resume(self.terminateSource);
    [self startServer];
}

- (void)startServer {
    if (self.paused || self.quitting || self.serverProcess > 0) {
        return;
    }
    int commandPipe[2];
    int statusPipe[2];
    if (pipe(commandPipe) != 0 || pipe(statusPipe) != 0) {
        NSLog(@"Mac Remote: cannot create pipes");
        return;
    }
    int commandRead = moveAboveStandardDescriptors(commandPipe[0]);
    int commandWrite = moveAboveStandardDescriptors(commandPipe[1]);
    int statusRead = moveAboveStandardDescriptors(statusPipe[0]);
    int statusWrite = moveAboveStandardDescriptors(statusPipe[1]);

    posix_spawn_file_actions_t actions;
    posix_spawn_file_actions_init(&actions);
    posix_spawn_file_actions_adddup2(&actions, commandRead, 3);
    posix_spawn_file_actions_adddup2(&actions, statusWrite, 4);

    NSString *python = [self.projectPath stringByAppendingPathComponent:@".venv/bin/python3"];
    NSString *server = [self.projectPath stringByAppendingPathComponent:@"server.py"];
    char *arguments[] = {(char *)python.fileSystemRepresentation, (char *)server.fileSystemRepresentation, NULL};

    NSMutableArray<NSString *> *environment = [NSMutableArray array];
    for (char **entry = environ; *entry != NULL; entry++) {
        if (strncmp(*entry, "MAC_REMOTE_CONTROL_FDS=", 23) != 0) {
            [environment addObject:@(*entry)];
        }
    }
    [environment addObject:@"MAC_REMOTE_CONTROL_FDS=3,4"];
    char **environmentList = calloc(environment.count + 1, sizeof(char *));
    for (NSUInteger index = 0; index < environment.count; index++) {
        environmentList[index] = (char *)environment[index].UTF8String;
    }

    pid_t process = 0;
    int spawnError = posix_spawn(&process, arguments[0], &actions, NULL, arguments, environmentList);
    free(environmentList);
    posix_spawn_file_actions_destroy(&actions);
    close(commandRead);
    close(statusWrite);
    if (spawnError != 0) {
        NSLog(@"Mac Remote: cannot start %@: %s", python, strerror(spawnError));
        close(commandWrite);
        close(statusRead);
        [self restartLater];
        return;
    }
    self.serverProcess = process;
    self.commandDescriptor = commandWrite;
    [self readStatusFrom:statusRead];
    [self watchServerExit:process];
}

- (void)readStatusFrom:(int)descriptor {
    __weak RemoteController *weakSelf = self;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), ^{
        FILE *stream = fdopen(descriptor, "r");
        if (stream == NULL) {
            close(descriptor);
            return;
        }
        char *line = NULL;
        size_t capacity = 0;
        while (getline(&line, &capacity, stream) > 0) {
            NSData *data = [NSData dataWithBytes:line length:strlen(line)];
            id parsed = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
            if ([parsed isKindOfClass:[NSDictionary class]]) {
                dispatch_async(dispatch_get_main_queue(), ^{
                    weakSelf.status = parsed;
                    [weakSelf refreshLinkWindow];
                });
            }
        }
        free(line);
        fclose(stream);
    });
}

- (void)watchServerExit:(pid_t)process {
    dispatch_source_t source = dispatch_source_create(DISPATCH_SOURCE_TYPE_PROC, (uintptr_t)process, DISPATCH_PROC_EXIT, dispatch_get_main_queue());
    __weak RemoteController *weakSelf = self;
    dispatch_source_set_event_handler(source, ^{
        int exitStatus = 0;
        waitpid(process, &exitStatus, 0);
        dispatch_source_cancel(source);
        [weakSelf serverExited];
    });
    self.exitSource = source;
    dispatch_resume(source);
}

- (void)serverExited {
    self.serverProcess = 0;
    self.exitSource = nil;
    if (self.commandDescriptor >= 0) {
        close(self.commandDescriptor);
        self.commandDescriptor = -1;
    }
    if (self.quitting) {
        exit(0);
    }
    [self restartLater];
}

- (void)restartLater {
    __weak RemoteController *weakSelf = self;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(RestartDelaySeconds * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
        [weakSelf startServer];
    });
}

- (void)stopServer {
    if (self.serverProcess > 0) {
        kill(self.serverProcess, SIGTERM);
    }
}

- (void)shutDown {
    self.quitting = YES;
    if (self.serverProcess <= 0) {
        exit(0);
    }
    [self stopServer];
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(QuitTimeoutSeconds * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
        exit(0);
    });
}

- (void)sendCommand:(NSString *)command {
    if (self.commandDescriptor < 0) {
        return;
    }
    NSData *line = [[command stringByAppendingString:@"\n"] dataUsingEncoding:NSUTF8StringEncoding];
    write(self.commandDescriptor, line.bytes, line.length);
}

- (NSArray<NSDictionary *> *)links {
    NSArray *links = self.status[@"links"];
    return [links isKindOfClass:[NSArray class]] ? links : @[];
}

- (NSMenuItem *)addItemTo:(NSMenu *)menu title:(NSString *)title action:(SEL)action {
    NSMenuItem *item = [menu addItemWithTitle:title action:action keyEquivalent:@""];
    item.target = self;
    item.enabled = action != NULL;
    return item;
}

- (void)menuNeedsUpdate:(NSMenu *)menu {
    [menu removeAllItems];
    BOOL running = self.serverProcess > 0 && !self.paused;
    NSString *state = self.paused ? @"Paused" : (running ? @"On" : @"Starting…");
    [self addItemTo:menu title:[NSString stringWithFormat:@"Mac Remote: %@", state] action:NULL];
    if (running) {
        NSInteger connections = [self.status[@"connections"] integerValue];
        NSString *connected = connections == 0 ? @"No iPhone connected" : connections == 1 ? @"1 iPhone connected" : [NSString stringWithFormat:@"%ld iPhones connected", (long)connections];
        [self addItemTo:menu title:connected action:NULL];
    }
    [menu addItem:[NSMenuItem separatorItem]];

    BOOL hasLinks = self.links.count > 0;
    [self addItemTo:menu title:@"Show Link and QR Code…" action:hasLinks ? @selector(showLinkWindow:) : NULL];
    [self addItemTo:menu title:@"Copy Link" action:hasLinks ? @selector(copyFirstLink:) : NULL];
    [menu addItem:[NSMenuItem separatorItem]];

    BOOL accessibility = AXIsProcessTrusted();
    NSMenuItem *accessibilityItem = [self addItemTo:menu title:accessibility ? @"Accessibility" : @"Turn On Accessibility…" action:accessibility ? NULL : @selector(openAccessibility:)];
    accessibilityItem.state = accessibility ? NSControlStateValueOn : NSControlStateValueOff;
    BOOL screenRecording = CGPreflightScreenCaptureAccess();
    NSMenuItem *screenItem = [self addItemTo:menu title:screenRecording ? @"Screen Recording" : @"Turn On Screen Recording (for Live Preview)…" action:screenRecording ? NULL : @selector(openScreenRecording:)];
    screenItem.state = screenRecording ? NSControlStateValueOn : NSControlStateValueOff;
    [menu addItem:[NSMenuItem separatorItem]];

    NSDictionary *about = [self.status[@"about"] isKindOfClass:[NSDictionary class]] ? self.status[@"about"] : @{};
    NSString *version = [about[@"version"] isKindOfClass:[NSString class]] ? about[@"version"] : nil;
    if (version != nil) {
        [self addItemTo:menu title:[version isEqualToString:@"dev"] ? @"Development copy" : [@"Version " stringByAppendingString:version] action:NULL];
    }
    NSString *latest = [about[@"latest"] isKindOfClass:[NSString class]] ? about[@"latest"] : nil;
    if (latest != nil) {
        BOOL updating = [about[@"updating"] boolValue];
        BOOL canUpdate = [about[@"canUpdate"] boolValue];
        NSString *title = updating ? @"Updating…" : canUpdate ? [NSString stringWithFormat:@"Update to %@", latest] : [NSString stringWithFormat:@"%@ available (git pull, then install.command)", latest];
        [self addItemTo:menu title:title action:(canUpdate && !updating) ? @selector(update:) : NULL];
    }
    [menu addItem:[NSMenuItem separatorItem]];

    [self addItemTo:menu title:self.paused ? @"Resume Remote" : @"Pause Remote" action:@selector(togglePause:)];
    [self addItemTo:menu title:@"Open Log" action:@selector(openLog:)];
    [self addItemTo:menu title:@"Quit Mac Remote" action:@selector(quitRemote:)];
    self.statusItem.button.appearsDisabled = self.paused;
}

- (NSImage *)codeImageForText:(NSString *)text {
    CIFilter *filter = [CIFilter filterWithName:@"CIQRCodeGenerator"];
    [filter setValue:[text dataUsingEncoding:NSUTF8StringEncoding] forKey:@"inputMessage"];
    [filter setValue:@"M" forKey:@"inputCorrectionLevel"];
    CIImage *output = [filter.outputImage imageBySamplingNearest];
    if (output == nil) {
        return nil;
    }
    CGFloat scale = floor(CodeSize / output.extent.size.width);
    CIImage *scaled = [output imageByApplyingTransform:CGAffineTransformMakeScale(scale, scale)];
    NSCIImageRep *representation = [NSCIImageRep imageRepWithCIImage:scaled];
    NSImage *image = [[NSImage alloc] initWithSize:representation.size];
    [image addRepresentation:representation];
    return image;
}

- (void)buildLinkWindow {
    NSWindow *window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 380, 470)
                                                   styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
                                                     backing:NSBackingStoreBuffered
                                                       defer:NO];
    window.title = @"Mac Remote";
    window.releasedWhenClosed = NO;
    NSView *content = window.contentView;

    NSTextField *heading = [NSTextField labelWithString:@"Scan with your iPhone's camera, then open the link in Safari."];
    heading.frame = NSMakeRect(20, 425, 340, 32);
    heading.lineBreakMode = NSLineBreakByWordWrapping;
    heading.maximumNumberOfLines = 2;
    [content addSubview:heading];

    self.linkChooser = [[NSPopUpButton alloc] initWithFrame:NSMakeRect(18, 388, 344, 28) pullsDown:NO];
    self.linkChooser.target = self;
    self.linkChooser.action = @selector(chooseLink:);
    [content addSubview:self.linkChooser];

    self.codeView = [[NSImageView alloc] initWithFrame:NSMakeRect(60, 118, CodeSize, CodeSize)];
    self.codeView.imageScaling = NSImageScaleProportionallyUpOrDown;
    [content addSubview:self.codeView];

    self.linkField = [NSTextField wrappingLabelWithString:@""];
    self.linkField.frame = NSMakeRect(20, 58, 340, 50);
    self.linkField.selectable = YES;
    self.linkField.font = [NSFont monospacedSystemFontOfSize:11 weight:NSFontWeightRegular];
    [content addSubview:self.linkField];

    NSButton *copyButton = [NSButton buttonWithTitle:@"Copy Link" target:self action:@selector(copyChosenLink:)];
    copyButton.frame = NSMakeRect(130, 16, 120, 32);
    [content addSubview:copyButton];

    NSTextField *warning = [NSTextField labelWithString:@"Anyone with this link can control this Mac."];
    warning.font = [NSFont systemFontOfSize:11];
    warning.textColor = NSColor.secondaryLabelColor;
    warning.frame = NSMakeRect(20, 0, 340, 16);
    warning.alignment = NSTextAlignmentCenter;
    [content addSubview:warning];
    self.linkWindow = window;
}

- (void)refreshLinkWindow {
    if (self.linkWindow == nil) {
        return;
    }
    NSArray<NSDictionary *> *links = self.links;
    NSInteger chosen = MAX(0, self.linkChooser.indexOfSelectedItem);
    [self.linkChooser removeAllItems];
    for (NSDictionary *link in links) {
        [self.linkChooser addItemWithTitle:[link[@"label"] description] ?: @"Link"];
    }
    if (links.count == 0) {
        self.codeView.image = nil;
        self.linkField.stringValue = @"Mac Remote is starting…";
        return;
    }
    chosen = MIN(chosen, (NSInteger)links.count - 1);
    [self.linkChooser selectItemAtIndex:chosen];
    NSString *url = [links[chosen][@"url"] description];
    self.codeView.image = [self codeImageForText:url];
    self.linkField.stringValue = url;
}

- (void)showLinkWindow:(id)sender {
    if (self.linkWindow == nil) {
        [self buildLinkWindow];
    }
    [self refreshLinkWindow];
    [self.linkWindow center];
    bringToFront();
    [self.linkWindow makeKeyAndOrderFront:nil];
}

- (void)chooseLink:(id)sender {
    [self refreshLinkWindow];
}

- (void)copyText:(NSString *)text {
    if (text.length == 0) {
        return;
    }
    [NSPasteboard.generalPasteboard clearContents];
    [NSPasteboard.generalPasteboard setString:text forType:NSPasteboardTypeString];
}

- (void)copyFirstLink:(id)sender {
    [self copyText:[self.links.firstObject[@"url"] description]];
}

- (void)copyChosenLink:(id)sender {
    [self copyText:self.linkField.stringValue];
}

- (void)openAccessibility:(id)sender {
    NSDictionary *options = @{(__bridge NSString *)kAXTrustedCheckOptionPrompt: @YES};
    AXIsProcessTrustedWithOptions((__bridge CFDictionaryRef)options);
    [NSWorkspace.sharedWorkspace openURL:[NSURL URLWithString:AccessibilitySettings]];
}

- (void)openScreenRecording:(id)sender {
    CGRequestScreenCaptureAccess();
    [NSWorkspace.sharedWorkspace openURL:[NSURL URLWithString:ScreenRecordingSettings]];
}

- (void)update:(id)sender {
    [self sendCommand:@"update"];
}

- (void)togglePause:(id)sender {
    self.paused = !self.paused;
    if (self.paused) {
        [self stopServer];
    } else {
        [self startServer];
    }
    self.statusItem.button.appearsDisabled = self.paused;
}

- (void)openLog:(id)sender {
    [NSWorkspace.sharedWorkspace openURL:[NSURL fileURLWithPath:self.logPath]];
}

- (void)quitRemote:(id)sender {
    NSAlert *alert = [NSAlert new];
    alert.messageText = @"Quit Mac Remote?";
    alert.informativeText = @"Your iPhone can't control this Mac until you log in again or reopen Mac Remote.";
    [alert addButtonWithTitle:@"Quit"];
    [alert addButtonWithTitle:@"Cancel"];
    bringToFront();
    if ([alert runModal] != NSAlertFirstButtonReturn) {
        return;
    }
    NSString *service = [NSString stringWithFormat:@"gui/%d/%@", getuid(), ServiceLabel];
    NSTask *task = [NSTask new];
    task.executableURL = [NSURL fileURLWithPath:@"/bin/launchctl"];
    task.arguments = @[@"bootout", service];
    if (![task launchAndReturnError:nil]) {
        [self shutDown];
    }
}

@end

static NSString *projectPathFromExecutable(void) {
    char executable[PATH_MAX];
    uint32_t size = sizeof executable;
    if (_NSGetExecutablePath(executable, &size) != 0) {
        return nil;
    }
    NSString *path = [@(executable) stringByResolvingSymlinksInPath];
    for (int level = 0; level < 4; level++) {
        path = [path stringByDeletingLastPathComponent];
    }
    return path;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSString *bundleIdentifier = NSBundle.mainBundle.bundleIdentifier;
        if (bundleIdentifier != nil && [NSRunningApplication runningApplicationsWithBundleIdentifier:bundleIdentifier].count > 1) {
            return 0;
        }
        NSString *projectPath = projectPathFromExecutable();
        if (projectPath == nil) {
            fprintf(stderr, "Mac Remote: cannot find its own location\n");
            return 1;
        }
        NSApplication *application = [NSApplication sharedApplication];
        application.activationPolicy = NSApplicationActivationPolicyAccessory;
        RemoteController *controller = [[RemoteController alloc] initWithProjectPath:projectPath];
        [controller start];
        [application run];
    }
    return 0;
}
