import * as vscode from "vscode";

const SECRET_TOKEN_KEY = "justforuser.pat";

interface NodeItem {
  id: string;
  kind: string;
  label: string;
  file: string | null;
  line: number | null;
  dependents: number;
}

interface CloneItem {
  a: string;
  b: string;
  kind: string;
  similarity: number;
}

interface WarningItem {
  kind: string;
  severity: "high" | "medium" | "low";
  message: string;
  node: string | null;
}

interface AnalysisSnapshot {
  root: string;
  nodes: NodeItem[];
  clones: CloneItem[];
  warnings: WarningItem[];
}

function isTurkish(): boolean {
  return (vscode.env.language || "en").toLowerCase().startsWith("tr");
}

function msg(tr: string, en: string): string {
  return isTurkish() ? tr : en;
}

export async function activate(context: vscode.ExtensionContext): Promise<void> {
  const diagnostics = vscode.languages.createDiagnosticCollection("justforuser");
  const lensChange = new vscode.EventEmitter<void>();
  let snapshot: AnalysisSnapshot | null = null;
  let panel: vscode.WebviewPanel | null = null;

  const statusBar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Right, 100);
  statusBar.command = "justforuser.openDashboard";
  statusBar.text = "justforuser";
  statusBar.tooltip = msg("Mimari Harita ve Kırılma Analizini Aç", "Open Architecture & Blast Radius Map");
  statusBar.show();
  context.subscriptions.push(statusBar, diagnostics);

  const serverUrl = (): string =>
    vscode.workspace.getConfiguration("justforuser").get<string>("serverUrl", "http://127.0.0.1:8765").replace(/\/+$/, "");

  const getHeaders = async (): Promise<Record<string, string>> => {
    const pat = await context.secrets.get(SECRET_TOKEN_KEY);
    return pat ? { Authorization: `Bearer ${pat}` } : {};
  };

  const fetchSnapshot = async (rescan = false): Promise<AnalysisSnapshot | null> => {
    try {
      const headers = await getHeaders();
      if (rescan) {
        await fetch(`${serverUrl()}/api/rescan`, { method: "POST", headers });
      }
      const res = await fetch(`${serverUrl()}/api/analysis`, { headers });
      if (res.status === 401) {
        statusBar.text = msg("justforuser (Giriş Gerekli)", "justforuser (Sign In)");
        statusBar.command = "justforuser.signIn";
        return null;
      }
      if (!res.ok) return null;
      const data = (await res.json()) as AnalysisSnapshot;
      snapshot = data;
      statusBar.command = "justforuser.openDashboard";
      statusBar.text = msg(
        `justforuser · ${data.clones.length} ikiz · ${data.warnings.length} uyarı`,
        `justforuser · ${data.clones.length} twins · ${data.warnings.length} warnings`,
      );
      publishDiagnostics(data);
      lensChange.fire();
      return data;
    } catch {
      statusBar.text = "justforuser (offline)";
      return null;
    }
  };

  const publishDiagnostics = (data: AnalysisSnapshot): void => {
    diagnostics.clear();
    const rootFolder = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
    if (!rootFolder) return;

    const byFile = new Map<string, vscode.Diagnostic[]>();
    const addDiag = (relFile: string, line: number, text: string, sev: vscode.DiagnosticSeverity) => {
      const ln = Math.max(0, line - 1);
      const range = new vscode.Range(new vscode.Position(ln, 0), new vscode.Position(ln, 120));
      const d = new vscode.Diagnostic(range, text, sev);
      d.source = "justforuser";
      if (!byFile.has(relFile)) byFile.set(relFile, []);
      byFile.get(relFile)!.push(d);
    };

    const nodeMap = new Map(data.nodes.map((n) => [n.id, n]));
    for (const w of data.warnings) {
      const linked = w.node ? nodeMap.get(w.node) : undefined;
      if (linked?.file) {
        const sev =
          w.severity === "high"
            ? vscode.DiagnosticSeverity.Error
            : w.severity === "medium"
              ? vscode.DiagnosticSeverity.Warning
              : vscode.DiagnosticSeverity.Information;
        addDiag(linked.file, linked.line ?? 1, w.message, sev);
      }
    }

    for (const c of data.clones) {
      const na = nodeMap.get(c.a);
      const nb = nodeMap.get(c.b);
      if (na?.file && nb) {
        const pct = Math.round(c.similarity * 100);
        const text = msg(
          `AST Yapısal İkiz (%${pct} ${c.kind}): «${nb.label}» (${nb.file}:${nb.line}) ile aynı mantık iskeletini paylaşıyor.`,
          `Structural AST Twin (${pct}% ${c.kind}): shares identical logic skeleton with «${nb.label}» (${nb.file}:${nb.line}).`,
        );
        addDiag(na.file, na.line ?? 1, text, vscode.DiagnosticSeverity.Warning);
      }
    }

    for (const [relFile, list] of byFile.entries()) {
      diagnostics.set(vscode.Uri.file(`${rootFolder}/${relFile}`), list);
    }
  };

  // ---------------- CodeLens Provider (Inline Blast Radius & Twin Counts)
  const lensProvider: vscode.CodeLensProvider = {
    onDidChangeCodeLenses: lensChange.event,
    provideCodeLenses(doc: vscode.TextDocument): vscode.CodeLens[] {
      if (!snapshot) return [];
      const rel = vscode.workspace.asRelativePath(doc.uri, false).replace(/\\/g, "/");
      const funcs = snapshot.nodes.filter((n) => n.kind === "func" && n.file && rel.endsWith(n.file));
      const out: vscode.CodeLens[] = [];

      for (const fn of funcs) {
        const twinCount = snapshot.clones.filter((c) => c.a === fn.id || c.b === fn.id).length;
        if (fn.dependents === 0 && twinCount === 0) continue;
        const ln = Math.max(0, (fn.line ?? 1) - 1);
        const range = new vscode.Range(new vscode.Position(ln, 0), new vscode.Position(ln, 0));
        const title = msg(
          `justforuser: ${fn.dependents} etkilenen düğüm` + (twinCount ? ` · ${twinCount} yapısal ikiz` : ""),
          `justforuser: ${fn.dependents} dependents` + (twinCount ? ` · ${twinCount} structural twins` : ""),
        );
        out.push(
          new vscode.CodeLens(range, {
            title,
            command: "justforuser.askAiWithImpact",
            arguments: [fn.id, fn.label],
          }),
        );
      }
      return out;
    },
  };

  context.subscriptions.push(
    vscode.languages.registerCodeLensProvider(
      [{ language: "python" }, { language: "typescript" }, { language: "typescriptreact" }, { language: "javascript" }],
      lensProvider,
    ),
  );

  // ---------------- Commands
  context.subscriptions.push(
    vscode.commands.registerCommand("justforuser.signIn", async () => {
      const token = await vscode.window.showInputBox({
        prompt: msg(
          "Web arayüzündeki «Hesap & Loglar» sekmesinden ürettiğiniz jfu_pat_... erişim anahtarını girin:",
          "Paste the Personal Access Token (jfu_pat_...) generated under «Account & Logs»:",
        ),
        placeHolder: "jfu_pat_...",
        password: true,
        ignoreFocusOut: true,
      });
      if (!token) return;
      await context.secrets.store(SECRET_TOKEN_KEY, token.trim());
      const ok = await fetchSnapshot(false);
      if (ok) {
        vscode.window.showInformationMessage(
          msg("justforuser kimlik doğrulaması başarılı.", "Signed in to justforuser successfully."),
        );
      } else {
        vscode.window.showWarningMessage(
          msg("Anahtar kaydedildi ancak sunucuya ulaşılamadı veya yetki reddedildi.", "Token saved, but server could not verify it."),
        );
      }
    }),

    vscode.commands.registerCommand("justforuser.signOut", async () => {
      await context.secrets.delete(SECRET_TOKEN_KEY);
      vscode.window.showInformationMessage(msg("justforuser oturumu kapatıldı.", "Signed out of justforuser."));
      await fetchSnapshot(false);
    }),

    vscode.commands.registerCommand("justforuser.refreshAnalysis", async () => {
      await fetchSnapshot(true);
    }),

    vscode.commands.registerCommand("justforuser.openDashboard", async () => {
      if (panel) {
        panel.reveal(vscode.ViewColumn.Beside);
        return;
      }
      panel = vscode.window.createWebviewPanel(
        "justforuserMap",
        "justforuser",
        vscode.ViewColumn.Beside,
        { enableScripts: true, retainContextWhenHidden: true },
      );
      panel.onDidDispose(() => {
        panel = null;
      });
      const url = serverUrl();
      const hostLocale = vscode.env.language || "en";
      panel.webview.html = `<!DOCTYPE html>
<html lang="${hostLocale}">
<head>
  <meta charset="UTF-8" />
  <style>html,body,iframe{margin:0;padding:0;width:100%;height:100%;border:0;background:#09090b;overflow:hidden;}</style>
</head>
<body>
  <iframe src="${url}" allow="clipboard-write"></iframe>
</body>
</html>`;
    }),

    vscode.commands.registerCommand("justforuser.askAiWithImpact", async (nodeIdArg?: unknown, labelArg?: unknown) => {
      let queryTarget = typeof nodeIdArg === "string" ? nodeIdArg : "";
      if (!queryTarget) {
        const ed = vscode.window.activeTextEditor;
        if (ed) {
          const r = ed.document.getWordRangeAtPosition(ed.selection.active);
          if (r) queryTarget = ed.document.getText(r);
        }
      }
      if (!queryTarget) return;

      const headers = await getHeaders();
      const searchRes = await fetch(`${serverUrl()}/api/search?q=${encodeURIComponent(queryTarget)}`, { headers });
      if (!searchRes.ok) return;
      const found = (await searchRes.json()) as NodeItem[];
      const chosen = found[0];
      if (!chosen) return;

      const impRes = await fetch(`${serverUrl()}/api/impact?node=${encodeURIComponent(chosen.id)}`, { headers });
      if (!impRes.ok) return;
      const imp = await impRes.json();

      const prompt = isTurkish()
        ? `«${labelArg ?? chosen.label}» bileşenini güvenli şekilde güncellememe yardım et.\n` +
          `justforuser Kırılma & İkiz Raporu:\n${JSON.stringify(imp, null, 2)}`
        : `Help me safely modify «${labelArg ?? chosen.label}» without breaking dependent layers or forgetting structural twins.\n` +
          `justforuser Blast Radius & Twin Context:\n${JSON.stringify(imp, null, 2)}`;

      await vscode.commands.executeCommand("workbench.action.chat.open", { query: prompt });
    }),
  );

  // ---------------- Automatic MCP + VS Code LM Tool Registration
  if (typeof vscode.lm?.registerMcpServerDefinitionProvider === "function") {
    context.subscriptions.push(
      vscode.lm.registerMcpServerDefinitionProvider("justforuser.mcpProvider", {
        async provideMcpServerDefinitions() {
          const cli = vscode.workspace.getConfiguration("justforuser").get<string>("cliExecutable", "jfu");
          const wsRoot = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath ?? ".";
          const pat = (await context.secrets.get(SECRET_TOKEN_KEY)) ?? "";
          return [
            new vscode.McpStdioServerDefinition("justforuser", cli, ["mcp", wsRoot], pat ? { JFU_TOKEN: pat } : {}),
          ];
        },
      }),
    );
  }

  if (typeof vscode.lm?.registerTool === "function") {
    context.subscriptions.push(
      vscode.lm.registerTool<{ target: string }>("justforuser_blast_radius", {
        async invoke(options) {
          const headers = await getHeaders();
          const sRes = await fetch(
            `${serverUrl()}/api/search?q=${encodeURIComponent(options.input.target)}`,
            { headers },
          );
          const matches = sRes.ok ? ((await sRes.json()) as NodeItem[]) : [];
          if (!matches.length) {
            return new vscode.LanguageModelToolResult([
              new vscode.LanguageModelTextPart(`No node matched '${options.input.target}'.`),
            ]);
          }
          const iRes = await fetch(`${serverUrl()}/api/impact?node=${encodeURIComponent(matches[0].id)}`, { headers });
          const text = iRes.ok ? JSON.stringify(await iRes.json(), null, 2) : "Failed to fetch impact.";
          return new vscode.LanguageModelToolResult([new vscode.LanguageModelTextPart(text)]);
        },
      }),
    );
  }

  context.subscriptions.push(vscode.workspace.onDidSaveTextDocument(() => fetchSnapshot(true)));
  await fetchSnapshot(false);
}

export function deactivate(): void {}
