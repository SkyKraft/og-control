// audiotap: what the Mac is playing, for the light show to dance to. A Core Audio process
// tap on everything (macOS 14.2+), so it hears the music whatever it plays through, with
// no loopback driver. Writes the sample rate on a line ("rate 48000"), then mono float32
// samples to stdout until stdout closes. `--exclude PID` leaves that process's own sound
// out (OG Control's built-in kit); it only counts once the process has made a sound, so
// when it does, audiotap stops and mk3_music starts it again, leaving it out. The first run asks for "System Audio Recording"
// permission (System Settings > Privacy & Security); without it the tap is silent.
//
// Built by scripts/build_app.sh (and mk3_music.py, from source):
//   swiftc -O -target arm64-apple-macos14.2 app/audiotap.swift -o build/audiotap
import CoreAudio
import Foundation

func fail(_ message: String) -> Never {
    FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
    exit(1)
}

func check(_ status: OSStatus, _ what: String) {
    if status != noErr { fail("\(what) failed: \(status)") }
}

func property<T>(_ object: AudioObjectID, _ selector: AudioObjectPropertySelector, _ value: inout T) -> OSStatus {
    var address = AudioObjectPropertyAddress(mSelector: selector, mScope: kAudioObjectPropertyScopeGlobal,
                                             mElement: kAudioObjectPropertyElementMain)
    var size = UInt32(MemoryLayout<T>.size)
    return withUnsafeMutableBytes(of: &value) { AudioObjectGetPropertyData(object, &address, 0, nil, &size, $0.baseAddress!) }
}

var outputDevice = AudioObjectID(kAudioObjectUnknown)
check(property(AudioObjectID(kAudioObjectSystemObject), kAudioHardwarePropertyDefaultOutputDevice, &outputDevice),
      "Finding the output device")
var outputUIDRef: Unmanaged<CFString>?
check(property(outputDevice, kAudioDevicePropertyDeviceUID, &outputUIDRef), "Reading the output device")
guard let outputUID = outputUIDRef?.takeRetainedValue() else { fail("The output device has no UID") }

func processObject(_ pid: pid_t) -> AudioObjectID? {
    var address = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyTranslatePIDToProcessObject,
                                             mScope: kAudioObjectPropertyScopeGlobal,
                                             mElement: kAudioObjectPropertyElementMain)
    var pid = pid
    var object = AudioObjectID(kAudioObjectUnknown)
    var size = UInt32(MemoryLayout<AudioObjectID>.size)
    let status = AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &address,
                                            UInt32(MemoryLayout<pid_t>.size), &pid, &size, &object)
    return status == noErr && object != kAudioObjectUnknown ? object : nil
}

var excludedPIDs: [pid_t] = []
let arguments = CommandLine.arguments
for (i, argument) in arguments.enumerated() where argument == "--exclude" && i + 1 < arguments.count {
    if let pid = pid_t(arguments[i + 1]) { excludedPIDs.append(pid) }
}
let excluded = excludedPIDs.compactMap(processObject)
let tap = CATapDescription(stereoGlobalTapButExcludeProcesses: excluded)
tap.uuid = UUID()
tap.isPrivate = true
tap.muteBehavior = .unmuted
var tapID = AudioObjectID(kAudioObjectUnknown)
check(AudioHardwareCreateProcessTap(tap, &tapID), "Creating the tap")

let aggregate: [String: Any] = [
    kAudioAggregateDeviceNameKey: "OG Control tap",
    kAudioAggregateDeviceUIDKey: UUID().uuidString,
    kAudioAggregateDeviceMainSubDeviceKey: outputUID as String,
    kAudioAggregateDeviceIsPrivateKey: true,
    kAudioAggregateDeviceIsStackedKey: false,
    kAudioAggregateDeviceTapAutoStartKey: true,
    kAudioAggregateDeviceSubDeviceListKey: [[kAudioSubDeviceUIDKey: outputUID as String]],
    kAudioAggregateDeviceTapListKey: [[kAudioSubTapDriftCompensationKey: true,
                                       kAudioSubTapUIDKey: tap.uuid.uuidString]],
]
var deviceID = AudioObjectID(kAudioObjectUnknown)
check(AudioHardwareCreateAggregateDevice(aggregate as CFDictionary, &deviceID), "Creating the aggregate device")

func cleanUp() {
    AudioHardwareDestroyAggregateDevice(deviceID)
    AudioHardwareDestroyProcessTap(tapID)
}

var format = AudioStreamBasicDescription()
check(property(tapID, kAudioTapPropertyFormat, &format), "Reading the tap's format")
guard format.mFormatID == kAudioFormatLinearPCM, format.mFormatFlags & kAudioFormatFlagIsFloat != 0,
      format.mBitsPerChannel == 32 else {
    cleanUp()
    fail("Unexpected tap format")
}
let channels = Int(format.mChannelsPerFrame)
let interleaved = format.mFormatFlags & kAudioFormatFlagIsNonInterleaved == 0
print("rate \(Int(format.mSampleRate))")
fflush(stdout)

signal(SIGPIPE, SIG_IGN)
var keepAlive: [Any] = []
let queue = DispatchQueue(label: "audiotap")
var procID: AudioDeviceIOProcID?
check(AudioDeviceCreateIOProcIDWithBlock(&procID, deviceID, queue) { _, input, _, _, _ in
    // The input holds the output device's own inputs (a microphone, say) first, then the
    // tap's streams: mix the tap's channels down to mono and write them out.
    let buffers = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: input))
    let tapBuffers = buffers.suffix(interleaved ? 1 : channels)
    guard let first = tapBuffers.first, let data = first.mData else { return }
    var mono: [Float]
    if interleaved {
        let samples = data.assumingMemoryBound(to: Float.self)
        let frames = Int(first.mDataByteSize) / 4 / max(channels, 1)
        mono = [Float](repeating: 0, count: frames)
        for f in 0..<frames {
            var sum: Float = 0
            for c in 0..<channels { sum += samples[f * channels + c] }
            mono[f] = sum / Float(channels)
        }
    } else {
        let frames = Int(first.mDataByteSize) / 4
        mono = [Float](repeating: 0, count: frames)
        for buffer in tapBuffers {
            guard let d = buffer.mData else { continue }
            let samples = d.assumingMemoryBound(to: Float.self)
            for f in 0..<frames { mono[f] += samples[f] / Float(tapBuffers.count) }
        }
    }
    let written = mono.withUnsafeBytes { write(STDOUT_FILENO, $0.baseAddress, $0.count) }
    if written < 0 {  // whoever was listening has gone
        cleanUp()
        exit(0)
    }
}, "Listening to the tap")
check(AudioDeviceStart(deviceID, procID), "Starting the tap")

// The tap runs on the output device's clock: when the Mac switches output (another
// interface plugged in, or this one unplugged), stop, and mk3_music starts a new tap.
var defaultOutput = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyDefaultOutputDevice,
                                               mScope: kAudioObjectPropertyScopeGlobal,
                                               mElement: kAudioObjectPropertyElementMain)
check(AudioObjectAddPropertyListenerBlock(AudioObjectID(kAudioObjectSystemObject), &defaultOutput, queue) { _, _ in
    FileHandle.standardError.write("The output device changed\n".data(using: .utf8)!)
    cleanUp()
    exit(0)
}, "Watching the output device")

// A process to leave out that wasn't making sound when we started may start to: start again.
let waiting = excludedPIDs.filter { processObject($0) == nil }
if !waiting.isEmpty {
    let timer = DispatchSource.makeTimerSource(queue: queue)
    timer.schedule(deadline: .now() + 1, repeating: 1)
    timer.setEventHandler {
        if waiting.contains(where: { processObject($0) != nil }) {
            FileHandle.standardError.write("A process to leave out started making sound\n".data(using: .utf8)!)
            cleanUp()
            exit(0)
        }
    }
    timer.resume()
    keepAlive.append(timer)
}

for sig in [SIGINT, SIGTERM, SIGHUP] {
    signal(sig) { _ in
        AudioHardwareDestroyAggregateDevice(deviceID)
        AudioHardwareDestroyProcessTap(tapID)
        exit(0)
    }
}
dispatchMain()
