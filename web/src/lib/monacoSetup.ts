// Monaco configuration for the Playground.
//
// Only the editor core and the JSON language are pulled in -- a plain-text model needs no
// language contribution -- which keeps the bundle far smaller than the full editor build.
// The editor's web workers are bundled by Vite (?worker imports) rather than fetched from
// a CDN, so the committed dist/ stays self-contained and works from a GitHub Pages
// subpath with relative asset URLs.
import * as monaco from 'monaco-editor/editor/editor.api.js';
import 'monaco-editor/language/json/monaco.contribution.js';
import editorWorker from 'monaco-editor/editor/editor.worker.js?worker';
import jsonWorker from 'monaco-editor/language/json/json.worker.js?worker';

let configured = false;

export function setupMonaco() {
  if (configured) return;
  configured = true;

  const w = self as unknown as { MonacoEnvironment?: monaco.Environment };
  w.MonacoEnvironment = {
    getWorker(_workerId: string, label: string) {
      if (label === 'json') return new jsonWorker();
      return new editorWorker();
    },
  };

  monaco.editor.defineTheme('e42-dark', {
    base: 'vs-dark',
    inherit: true,
    rules: [],
    colors: {
      'editor.background': '#18181b', // zinc-900
      'editorGutter.background': '#18181b',
      'editor.lineHighlightBackground': '#27272a',
    },
  });
}

export { monaco };