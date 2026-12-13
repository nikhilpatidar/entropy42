import { useEffect, useRef, useState } from 'react';
import { monaco, setupMonaco } from '../lib/monacoSetup';

export type EditorLanguage = 'json' | 'plaintext';

interface CodeEditorProps {
  value: string;
  language: EditorLanguage;
  onChange: (value: string) => void;
  height?: number;
  label: string;
}

/** Below this width the editor drops line numbers, the minimap and word wrap. */
const NARROW = 640;

function useNarrow() {
  const [narrow, setNarrow] = useState(
    () => typeof window !== 'undefined' && window.innerWidth < NARROW,
  );
  useEffect(() => {
    const mq = window.matchMedia(`(max-width: ${NARROW - 1}px)`);
    const update = () => setNarrow(mq.matches);
    update();
    mq.addEventListener('change', update);
    return () => mq.removeEventListener('change', update);
  }, []);
  return narrow;
}

export function CodeEditor({ value, language, onChange, height = 320, label }: CodeEditorProps) {
  const hostRef = useRef<HTMLDivElement>(null);
  const editorRef = useRef<monaco.editor.IStandaloneCodeEditor | null>(null);
  const onChangeRef = useRef(onChange);
  const narrow = useNarrow();
  onChangeRef.current = onChange;

  // Create once. Everything that depends on props is applied by the effects below, so
  // typing is never interrupted by a re-render.
  useEffect(() => {
    setupMonaco();
    const host = hostRef.current;
    if (!host) return;
    const editor = monaco.editor.create(host, {
      value,
      language: 'plaintext',
      theme: 'e42-dark',
      automaticLayout: true,
      minimap: { enabled: false },
      scrollbar: { verticalScrollbarSize: 10, horizontalScrollbarSize: 10 },
      scrollBeyondLastLine: false,
      fontSize: 13,
      lineHeight: 19,
      fontLigatures: false,
      tabSize: 2,
      renderLineHighlight: 'line',
      ariaLabel: label,
    });
    editorRef.current = editor;
    editor.onDidChangeModelContent(() => {
      onChangeRef.current(editor.getValue());
    });
    return () => {
      editor.dispose();
      editorRef.current = null;
    };
  }, []);

  // Language switch (JSON <-> plain text) without recreating the editor.
  useEffect(() => {
    const model = editorRef.current?.getModel();
    if (model) monaco.editor.setModelLanguage(model, language === 'json' ? 'json' : 'plaintext');
  }, [language]);

  // External changes (example datasets, file upload) replace the buffer; the user's own
  // typing leaves `value` in step already, so this is a no-op then.
  useEffect(() => {
    const editor = editorRef.current;
    if (!editor) return;
    if (editor.getValue() === value) return;
    editor.setValue(value);
  }, [value]);

  // Narrow screens: no line-number gutter, smaller type, wrapped lines.
  useEffect(() => {
    const editor = editorRef.current;
    if (!editor) return;
    editor.updateOptions({
      lineNumbers: narrow ? 'off' : 'on',
      fontSize: narrow ? 12 : 13,
      lineHeight: narrow ? 17 : 19,
      wordWrap: narrow ? 'on' : 'off',
      padding: { top: 8, bottom: 8 },
    });
  }, [narrow]);

  return (
    <div
      ref={hostRef}
      className="w-full overflow-hidden rounded-lg border border-zinc-800 focus-within:border-teal-600"
      style={{ height }}
    />
  );
}