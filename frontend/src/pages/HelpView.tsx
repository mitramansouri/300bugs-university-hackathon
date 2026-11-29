export function HelpView() {
  return (
    <main className="view-content utility-view">
      <header className="page-title">
        <h1>Help</h1>
        <p>A short guide to checking a pipe video.</p>
      </header>
      <section className="content-card help-card">
        <h2>How to use PipeScout</h2>
        <ol className="help-steps">
          <li><strong>Choose a video.</strong> Upload an MP4, MOV, AVI or MKV file up to 2 GB. Analysis starts automatically.</li>
          <li><strong>Review the evidence.</strong> Compare the original and highlighted videos. Select a mark on the timeline to inspect a crack. The times under the timeline show when each crack is first seen; select one to jump there.</li>
          <li><strong>Ask a question.</strong> Open Ask AI for plain-language context about the selected crack or the whole pipe.</li>
        </ol>
      </section>
    </main>
  );
}
