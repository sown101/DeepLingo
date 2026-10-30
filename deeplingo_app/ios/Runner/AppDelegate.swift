import Flutter
import UIKit

@main
@objc class AppDelegate: FlutterAppDelegate, FlutterImplicitEngineDelegate, UIDocumentPickerDelegate {
  private var exportChannel: FlutterMethodChannel?
  private var exportResult: FlutterResult?
  private var exportDirectory: URL?

  override func application(
    _ application: UIApplication,
    didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?
  ) -> Bool {
    return super.application(application, didFinishLaunchingWithOptions: launchOptions)
  }

  func didInitializeImplicitFlutterEngine(_ engineBridge: FlutterImplicitEngineBridge) {
    GeneratedPluginRegistrant.register(with: engineBridge.pluginRegistry)
    guard let registrar = engineBridge.pluginRegistry.registrar(forPlugin: "DeepLingoDataExport") else { return }
    let channel = FlutterMethodChannel(name: "deeplingo/export", binaryMessenger: registrar.messenger())
    exportChannel = channel
    channel.setMethodCallHandler { [weak self] call, result in
      guard call.method == "saveExport" else { result(FlutterMethodNotImplemented); return }
      guard let self = self, self.exportResult == nil,
        let args = call.arguments as? [String: Any], let json = args["json"] as? String else {
        result(FlutterError(code: "export_unavailable", message: "The export cannot be saved right now.", details: nil))
        return
      }
      guard var controller = UIApplication.shared.connectedScenes
        .compactMap({ $0 as? UIWindowScene }).flatMap({ $0.windows })
        .first(where: { $0.isKeyWindow })?.rootViewController else {
        result(FlutterError(code: "export_unavailable", message: "The save picker could not be opened.", details: nil))
        return
      }
      while let presented = controller.presentedViewController { controller = presented }
      let directory = FileManager.default.temporaryDirectory.appendingPathComponent("deeplingo-export-" + UUID().uuidString)
      do {
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        self.exportDirectory = directory
        let file = directory.appendingPathComponent("deeplingo-my-data.json")
        try Data(json.utf8).write(to: file, options: .atomic)
        let picker: UIDocumentPickerViewController
        if #available(iOS 14.0, *) { picker = UIDocumentPickerViewController(forExporting: [file], asCopy: true) }
        else { picker = UIDocumentPickerViewController(url: file, in: .exportToService) }
        picker.delegate = self
        self.exportResult = result
        controller.present(picker, animated: true)
      } catch {
        self.finishExport(error: true)
        result(FlutterError(code: "export_failed", message: "The export could not be saved.", details: nil))
      }
    }
  }

  func documentPicker(_ controller: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
    finishExport(saved: true)
  }

  func documentPickerWasCancelled(_ controller: UIDocumentPickerViewController) {
    finishExport(saved: false)
  }

  private func finishExport(saved: Bool = false, error: Bool = false) {
    if let directory = exportDirectory { try? FileManager.default.removeItem(at: directory) }
    exportDirectory = nil
    let result = exportResult
    exportResult = nil
    if !error { result?(saved) }
  }
}
