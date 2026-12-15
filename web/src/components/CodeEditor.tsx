import { useEffect, useRef, useState } from 'react';
import { monaco, setupMonaco } from '../lib/monacoSetup';

export type EditorLanguage = 'json' | 'plaintext';

interface CodeEditorProps {
  value: string;
  language: EditorLanguage;
  onChange: (value: string) => void;
  /** The editor's height in CSS pixels, or any CSS length. */
  height?: number | string;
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
  // Set while the component writes the model itself, so that write is not reported back as
  // a user edit.
  const selfWrite = useRef(false);

  // Monaco joins a model's lines with the editor's end-of-line sequence, which it detects
  // from the content: paste a CSV whose lines end in CRLF and every line break -- including
  // one inside a quoted field -- comes back as CRLF, quietly changing the data. Asking for
  // LF explicitly keeps the round trip honest, whatever the pasted file used.
  const readValue = (editor: monaco.editor.IStandaloneCodeEditor): string => {
    const model = editor.getModel();
    return model
      ? model.getValue(monaco.editor.EndOfLinePreference.LF)
      : editor.getValue();
  };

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
      if (selfWrite.current) return;
      onChangeRef.current(readValue(editor));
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

  // External changes (example datasets, file upload) replace the buffer. The editor's own
  // write is not fed back: it normalises line endings, so an uploaded file would otherwise
  // come back with different text than the one the user chose.
  useEffect(() => {
    const editor = editorRef.current;
    if (!editor) return;
    if (readValue(editor) === value) return;
    selfWrite.current = true;
    editor.setValue(value);
    selfWrite.current = false;
  }, [value]);

  // Narrow screens: no line-number gutter, wrapped lines. The type stays at 13px: Monaco
  // is not a form field, so it does not trigger the iOS zoom, and 12px is genuinely hard
  // to read on a phone.
  useEffect(() => {
    const editor = editorRef.current;
    if (!editor) return;
    editor.updateOptions({
      lineNumbers: narrow ? 'off' : 'on',
      fontSize: 13,
      lineHeight: 19,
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
