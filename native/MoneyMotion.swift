import AppKit
import WebKit
import CryptoKit

let origin = "https://127.0.0.1:8742"
let home = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/MoneyMotion")

final class Desktop: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    let process = Process()
    var window: NSWindow!
    var pin = ""
    var closing = false
    var downloads = [WKDownload]()
    func fail(_ message:String) {
        if closing { return }
        let alert = NSAlert()
        alert.messageText = "MoneyMotion is locked"
        alert.informativeText = message
        alert.runModal()
        NSApp.terminate(nil)
    }
    func applicationDidFinishLaunching(_ note: Notification) {
        let menu = NSMenu()
        let main = NSMenu()
        main.addItem(withTitle:"Quit MoneyMotion", action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        let mainItem=NSMenuItem();menu.addItem(mainItem);mainItem.submenu=main
        let edit = NSMenu(title:"Edit")
        for (title,key,action) in [("Undo","z","undo:"),("Cut","x","cut:"),("Copy","c","copy:"),("Paste","v","paste:"),("Select All","a","selectAll:")] {
            edit.addItem(withTitle:title, action:Selector(action),keyEquivalent:key)
        }
        let editItem=NSMenuItem();menu.addItem(editItem);editItem.submenu=edit
        NSApp.mainMenu=menu
        window = NSWindow(contentRect:NSRect(x:0,y:0,width:1150,height:780),styleMask:[.titled,.closable,.miniaturizable,.resizable],backing:.buffered,defer:false)
        window.title="MoneyMotion · Private household"
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        let label=NSTextField(labelWithString:"Verifying local ledger and starting MoneyMotion…")
        label.frame=NSRect(x:40,y:670,width:700,height:32)
        window.contentView?.addSubview(label)
        let pipe=Pipe()
        process.executableURL=home.appendingPathComponent("runtime-env/bin/python")
        process.arguments=["-I","-B",home.appendingPathComponent("control/controller.py").path,"window"]
        process.currentDirectoryURL=home
        process.environment=["HOME":FileManager.default.homeDirectoryForCurrentUser.path,"PATH":"/usr/bin:/bin:/usr/sbin:/sbin"]
        process.standardInput=FileHandle.nullDevice
        process.standardOutput=pipe
        process.standardError=FileHandle.nullDevice
        process.terminationHandler={ _ in DispatchQueue.main.async {
            self.fail("The local service stopped. Check disk space, FileVault, backup status and whether another copy is running. No database was replaced.")
        }}
        do { try process.run() } catch { fail("Unable to start the installed runtime.");return }
        DispatchQueue.global().async {
            let data=pipe.fileHandleForReading.availableData
            guard let result=try? JSONDecoder().decode([String:String].self,from:data) else {return}
            DispatchQueue.main.async {self.load(result)}
        }
    }
    func load(_ values:[String:String]){
        guard let hash=values["pin"],let token=values["token"],hash.count==64,
              token.range(of:"^[A-Za-z0-9_-]*$",options:.regularExpression) != nil else {fail("Invalid local handshake.");return}
        pin=hash
        let config=WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.userContentController.addUserScript(WKUserScript(source:"if(location.origin==='\(origin)')window.__moneyMotionActivation='\(token)'",injectionTime:.atDocumentStart,forMainFrameOnly:true))
        let web=WKWebView(frame:window.contentView!.bounds,configuration:config)
        web.navigationDelegate=self
        web.uiDelegate=self
        window.contentView=web
        web.load(URLRequest(url:URL(string:origin+"/")!))
    }
    func webView(_ webView: WKWebView, didReceive challenge:URLAuthenticationChallenge,completionHandler: @escaping (URLSession.AuthChallengeDisposition,URLCredential?)->Void) {
        let p=challenge.protectionSpace
        if p.host=="127.0.0.1",p.port==8742,p.authenticationMethod==NSURLAuthenticationMethodServerTrust,
           let trust=p.serverTrust,let cert=(SecTrustCopyCertificateChain(trust) as? [SecCertificate])?.first {
            let hash=SHA256.hash(data:SecCertificateCopyData(cert) as Data).map{String(format:"%02x",$0)}.joined()
            if hash==pin {completionHandler(.useCredential,URLCredential(trust:trust));return}
        }
        completionHandler(.cancelAuthenticationChallenge,nil)
    }
    func webView(_ view:WKWebView, decidePolicyFor action:WKNavigationAction,decisionHandler:@escaping(WKNavigationActionPolicy)->Void){
        let link=action.request.url?.absoluteString ?? ""
        if action.shouldPerformDownload && link.hasPrefix("blob:"+origin+"/"){decisionHandler(.download);return}
        decisionHandler(link==origin+"/" ? .allow:.cancel)
    }
    func webView(_ view:WKWebView,navigationAction:WKNavigationAction,didBecome download:WKDownload){
        downloads.append(download);download.delegate=self
    }
    func download(_ download:WKDownload,decideDestinationUsing response:URLResponse,suggestedFilename:String,completionHandler:@escaping(URL?)->Void){
        let panel=NSSavePanel()
        panel.nameFieldStringValue="ledger.csv"
        panel.message="This export is unencrypted. Save only to protected local storage."
        completionHandler(panel.runModal() == .OK ? panel.url:nil)
    }
    func webView(_ view:WKWebView,runOpenPanelWith parameters:WKOpenPanelParameters, initiatedByFrame frame:WKFrameInfo,completionHandler:@escaping([URL]?)->Void){
        let panel=NSOpenPanel()
        panel.allowsMultipleSelection=parameters.allowsMultipleSelection
        completionHandler(panel.runModal() == .OK ? panel.urls:nil)
    }
    func webView(_ view:WKWebView,runJavaScriptConfirmPanelWithMessage message:String,initiatedByFrame frame: WKFrameInfo,completionHandler:@escaping(Bool)->Void){
        let alert=NSAlert()
        alert.messageText=message
        alert.addButton(withTitle:"Confirm")
        alert.addButton(withTitle:"Cancel")
        completionHandler(alert.runModal() == .alertFirstButtonReturn)
    }
    func webView(_ view:WKWebView,runJavaScriptAlertPanelWithMessage message:String,initiatedByFrame frame: WKFrameInfo,completionHandler:@escaping()->Void){
        let alert=NSAlert();alert.messageText=message;alert.runModal();completionHandler()
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool{return true}
    func applicationWillTerminate(_ note:Notification){
        closing=true
        if process.isRunning {process.terminate();process.waitUntilExit()}
    }
}
let app=NSApplication.shared
let delegate=Desktop()
app.delegate=delegate
app.setActivationPolicy(.regular)
app.run()
