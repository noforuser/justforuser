declare module "vscode" {
  export interface Disposable {
    dispose(): unknown;
  }

  export interface SecretStorage {
    get(key: string): Thenable<string | undefined>;
    store(key: string, value: string): Thenable<void>;
    delete(key: string): Thenable<void>;
  }

  export interface ExtensionContext {
    subscriptions: Disposable[];
    secrets: SecretStorage;
    extensionPath: string;
  }

  export class Position {
    constructor(public readonly line: number, public readonly character: number);
  }

  export class Range {
    constructor(public readonly start: Position, public readonly end: Position);
  }

  export class Uri {
    static file(path: string): Uri;
    static parse(value: string): Uri;
    readonly fsPath: string;
    toString(): string;
  }

  export interface TextDocument {
    uri: Uri;
    languageId: string;
    getText(range?: Range): string;
    getWordRangeAtPosition(pos: Position): Range | undefined;
  }

  export interface Command {
    title: string;
    command: string;
    arguments?: unknown[];
    tooltip?: string;
  }

  export class CodeLens {
    constructor(public range: Range, public command?: Command);
  }

  export interface CodeLensProvider {
    onDidChangeCodeLenses?: Event<void>;
    provideCodeLenses(document: TextDocument): CodeLens[] | Thenable<CodeLens[]>;
  }

  export class EventEmitter<T> {
    readonly event: Event<T>;
    fire(data: T): void;
    dispose(): void;
  }

  export type Event<T> = (listener: (e: T) => unknown) => Disposable;

  export enum DiagnosticSeverity {
    Error = 0,
    Warning = 1,
    Information = 2,
    Hint = 3,
  }

  export class Diagnostic {
    source?: string;
    constructor(public range: Range, public message: string, public severity?: DiagnosticSeverity);
  }

  export interface DiagnosticCollection extends Disposable {
    set(uri: Uri, diagnostics: readonly Diagnostic[] | undefined): void;
    clear(): void;
  }

  export interface StatusBarItem extends Disposable {
    text: string;
    tooltip?: string;
    command?: string;
    show(): void;
  }

  export enum StatusBarAlignment {
    Left = 1,
    Right = 2,
  }

  export enum ViewColumn {
    One = 1,
    Beside = -2,
  }

  export interface Webview {
    html: string;
    asWebviewUri(localResource: Uri): Uri;
  }

  export interface WebviewPanel extends Disposable {
    webview: Webview;
    reveal(column?: ViewColumn): void;
    onDidDispose: Event<void>;
  }

  export class McpStdioServerDefinition {
    constructor(
      public label: string,
      public command: string,
      public args?: string[],
      public env?: Record<string, string | number | null>,
    );
  }

  export class LanguageModelToolResult {
    constructor(public content: LanguageModelTextPart[]);
  }

  export class LanguageModelTextPart {
    constructor(public value: string);
  }

  export namespace env {
    export const language: string;
  }

  export namespace workspace {
    export const workspaceFolders: readonly { uri: Uri; name: string }[] | undefined;
    export function getConfiguration(section?: string): { get<T>(key: string, defaultValue?: T): T };
    export function asRelativePath(pathOrUri: string | Uri, includeWorkspaceFolder?: boolean): string;
    export function onDidSaveTextDocument(listener: (doc: TextDocument) => unknown): Disposable;
  }

  export namespace window {
    export const activeTextEditor: { document: TextDocument; selection: { active: Position } } | undefined;
    export function showInputBox(options?: {
      prompt?: string;
      placeHolder?: string;
      password?: boolean;
      value?: string;
      ignoreFocusOut?: boolean;
    }): Thenable<string | undefined>;
    export function showInformationMessage(message: string, ...items: string[]): Thenable<string | undefined>;
    export function showWarningMessage(message: string, ...items: string[]): Thenable<string | undefined>;
    export function showErrorMessage(message: string): Thenable<string | undefined>;
    export function createStatusBarItem(alignment?: StatusBarAlignment, priority?: number): StatusBarItem;
    export function createWebviewPanel(
      viewType: string,
      title: string,
      showOptions: ViewColumn,
      options?: { enableScripts?: boolean; retainContextWhenHidden?: boolean },
    ): WebviewPanel;
  }

  export namespace commands {
    export function registerCommand(command: string, callback: (...args: unknown[]) => unknown): Disposable;
    export function executeCommand(command: string, ...rest: unknown[]): Thenable<unknown>;
  }

  export namespace languages {
    export function registerCodeLensProvider(
      selector: string | { language: string }[],
      provider: CodeLensProvider,
    ): Disposable;
    export function createDiagnosticCollection(name?: string): DiagnosticCollection;
  }

  export namespace lm {
    export function registerMcpServerDefinitionProvider(
      id: string,
      provider: { provideMcpServerDefinitions(): Thenable<McpStdioServerDefinition[]> | McpStdioServerDefinition[] },
    ): Disposable;
    export function registerTool<T>(
      name: string,
      tool: { invoke(options: { input: T }): Thenable<LanguageModelToolResult> },
    ): Disposable;
  }
}
