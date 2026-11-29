import Foundation
import Vision
import CoreML

// Foreground instances are proposals, not guaranteed character identities.
@available(macOS 14.0, *)
func cpuOnly(_ request: VNRequest) throws {
    for (stage, devices) in try request.supportedComputeStageDevices {
        guard let cpu = devices.first(where: { if case .cpu = $0 { return true }; return false }) else {
            // Some foreground stages omit CPU from the modern device list even
            // though Vision supports its CPU-only compatibility execution path.
            request.usesCPUOnly = true
            return
        }
        request.setComputeDevice(cpu, for: stage)
    }
}

func points(_ contour: VNContour) -> [[Double]] {
    contour.normalizedPoints.map { [Double($0.x), 1 - Double($0.y)] }
}
func area(_ points: [[Double]]) -> Double {
    guard points.count >= 3 else { return 0 }
    return abs(points.indices.reduce(0) { result, i in
        let a = points[i], b = points[(i + 1) % points.count]
        return result + a[0] * b[1] - b[0] * a[1]
    }) / 2
}

@available(macOS 14.0, *)
func run() throws {
    guard CommandLine.arguments.count == 2 else { throw NSError(domain: "Input", code: 1) }
    let handler = VNImageRequestHandler(url: URL(fileURLWithPath: CommandLine.arguments[1]), options: [:])
    let request = VNGenerateForegroundInstanceMaskRequest()
    try cpuOnly(request)
    try handler.perform([request])
    var proposals: [[String: Any]] = []
    if let observation = request.results?.first {
        for instance in observation.allInstances.prefix(6) {
            let mask = try observation.generateScaledMaskForImage(forInstances: IndexSet(integer: instance), from: handler)
            let contours = VNDetectContoursRequest()
            contours.detectsDarkOnLight = false
            contours.contrastAdjustment = 1
            contours.maximumImageDimension = 512
            try cpuOnly(contours)
            try VNImageRequestHandler(cvPixelBuffer: mask, options: [:]).perform([contours])
            let candidates = (contours.results?.first?.topLevelContours ?? []).sorted { area(points($0)) > area(points($1)) }
            guard let largest = candidates.first, area(points(largest)) > 0.0001 else { continue }
            let polygon = points(try largest.polygonApproximation(epsilon: 0.003))
            if polygon.count >= 3 && polygon.count <= 512 && (candidates.count == 1 || area(points(candidates[1])) < area(points(largest)) * 0.05) {
                proposals.append(["kind": "polygon", "points": polygon])
            } else {
                let all = candidates.flatMap { points($0) }
                let left = all.map { $0[0] }.min()!, right = all.map { $0[0] }.max()!
                let top = all.map { $0[1] }.min()!, bottom = all.map { $0[1] }.max()!
                proposals.append(["kind": "box", "points": [[left, top], [right, bottom]]])
            }
        }
    }
    let result = try JSONSerialization.data(withJSONObject: ["proposals": proposals])
    FileHandle.standardOutput.write(result)
}

if #available(macOS 14.0, *) {
    do { try run() } catch { exit(1) }
} else { exit(2) }
