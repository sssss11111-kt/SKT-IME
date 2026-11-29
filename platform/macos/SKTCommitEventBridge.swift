import Darwin
import Foundation

enum SKTCommitEventBridge {
  private typealias PushFunction = @convention(c) (UnsafePointer<CChar>?) -> Void

  static func push(_ text: String) {
    guard let handle = dlopen(nil, RTLD_LAZY),
          let symbol = dlsym(handle, "_skt_commit_event_push") else {
      return
    }
    let push = unsafeBitCast(symbol, to: PushFunction.self)
    text.withCString { push($0) }
    sendToLearningService(text)
  }

  private static func sendToLearningService(_ text: String) {
    guard let url = URL(string: "http://127.0.0.1:8765/learning/commit") else { return }
    var request = URLRequest(url: url)
    request.httpMethod = "POST"
    request.setValue("application/json", forHTTPHeaderField: "Content-Type")
    request.httpBody = try? JSONSerialization.data(withJSONObject: ["text": text], options: [])
    URLSession.shared.dataTask(with: request) { _, _, _ in }.resume()
  }
}
