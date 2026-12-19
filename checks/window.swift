// macOS CI only. Inspect the launched app's window bounds without reading its contents.
import CoreGraphics
import Foundation

let pid = Int(CommandLine.arguments[1])!
let deadline = Date().addingTimeInterval(40)
while Date() < deadline {
    let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements],
                                              kCGNullWindowID) as? [[String: Any]] ?? []
    for row in windows {
        guard row[kCGWindowOwnerPID as String] as? Int == pid,
              row[kCGWindowLayer as String] as? Int == 0,
              let bounds = row[kCGWindowBounds as String] as? [String: Any],
              let width = bounds["Width"] as? NSNumber, width.intValue >= 240,
              let height = bounds["Height"] as? NSNumber, height.intValue >= 180 else { continue }
        print("::notice::Visible app window \(width) x \(height)")
        exit(0)
    }
    Thread.sleep(forTimeInterval: 0.5)
}
print("No visible window for the launched app")
exit(1)
