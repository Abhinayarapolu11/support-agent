// Renders the small markdown subset used by the policy docs: headings, paragraphs and bullet lists.
export function MarkdownLite({ markdown }: { markdown: string }) {
  const blocks: React.ReactNode[] = [];
  let list: string[] = [];

  const flush = () => {
    if (list.length > 0) {
      blocks.push(
        <ul key={`ul-${blocks.length}`} className="list-disc space-y-1 pl-6 marker:text-sky">
          {list.map((item, i) => <li key={i}>{item}</li>)}
        </ul>,
      );
      list = [];
    }
  };

  for (const raw of markdown.split("\n")) {
    const line = raw.trim();
    if (line.startsWith("- ")) {
      list.push(line.slice(2));
      continue;
    }
    flush();
    if (line === "") continue;
    if (line.startsWith("# ")) {
      blocks.push(<h1 key={blocks.length} className="font-display text-3xl font-extrabold tracking-tight">{line.slice(2)}</h1>);
    } else if (line.startsWith("## ")) {
      blocks.push(<h2 key={blocks.length} className="mt-6 font-display text-lg font-bold">{line.slice(3)}</h2>);
    } else {
      blocks.push(<p key={blocks.length} className="leading-relaxed">{line}</p>);
    }
  }
  flush();

  return <div className="space-y-3">{blocks}</div>;
}
