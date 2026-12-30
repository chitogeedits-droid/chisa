const path = require("path");
const { LanguageClient, TransportKind } = require("vscode-languageclient/node");

let client;

function activate(context) {
  const pythonCmd = process.env.CHISA_PYTHON || "python";
  const serverOptions = {
    command: pythonCmd,
    args: ["-m", "chisa", "lsp"],
    transport: TransportKind.stdio,
  };
  const clientOptions = {
    documentSelector: [{ scheme: "file", language: "chisa" }],
  };
  client = new LanguageClient("chisa-lsp", "Chisa Language Server", serverOptions, clientOptions);
  context.subscriptions.push(client.start());
}

function deactivate() {
  if (!client) return undefined;
  return client.stop();
}

module.exports = { activate, deactivate };
