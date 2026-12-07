"use client";

import { Fragment, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { apiBlob } from "@/lib/api";

export function AuthImage({
  path,
  alt,
  className = "",
}: {
  path: string;
  alt: string;
  className?: string;
}) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let objectUrl: string | null = null;
    let cancelled = false;
    setSrc(null);
    setFailed(false);
    apiBlob(path)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setSrc(objectUrl);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [path]);

  if (failed) {
    return (
      <div className="flex h-32 items-center justify-center rounded-xl border border-dashed border-white/10 text-[11px] text-slate-500">
        Chart unavailable
      </div>
    );
  }
  if (!src) {
    return <div className={`animate-pulse rounded-xl bg-white/[0.04] ${className}`} style={{ minHeight: 180 }} />;
  }
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={src} alt={alt} className={`rounded-xl border border-white/[0.06] bg-white ${className}`} />;
}

function slugify(value: string): string {
  return value.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");
}

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  // Markdown emphasis may use asterisks or underscores. Underscores only count
  // when they delimit a whole word, so snake_case identifiers such as soil_ph
  // survive untouched.
  const pattern =
    /(\*\*[^*]+\*\*|(?<![A-Za-z0-9])__([^_\n]+)__(?![A-Za-z0-9])|(?<![A-Za-z0-9])_([^_\n]+)_(?![A-Za-z0-9])|\*[^*\n]+\*|`[^`]+`|\[[^\]]+\]\((https?:\/\/[^)\s]+)\))/g;
  const nodes: ReactNode[] = [];
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let index = 0;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) nodes.push(text.slice(lastIndex, match.index));
    const token = match[0];
    const key = `${keyPrefix}-${index++}`;
    if (token.startsWith("**")) {
      nodes.push(<strong key={key} className="font-semibold text-slate-100">{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("__")) {
      nodes.push(<strong key={key} className="font-semibold text-slate-100">{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("`")) {
      nodes.push(
        <code key={key} className="rounded bg-white/[0.07] px-1.5 py-0.5 font-mono text-[0.85em] text-accent-soft">
          {token.slice(1, -1)}
        </code>,
      );
    } else if (token.startsWith("[")) {
      const linkMatch = /^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/.exec(token);
      if (linkMatch) {
        nodes.push(
          <a
            key={key}
            href={linkMatch[2]}
            target="_blank"
            rel="noreferrer noopener"
            className="text-accent-soft underline decoration-accent/30 underline-offset-2 hover:decoration-accent"
          >
            {linkMatch[1]}
          </a>,
        );
      } else {
        nodes.push(token);
      }
    } else {
      nodes.push(<em key={key} className="text-slate-300">{token.slice(1, -1)}</em>);
    }
    lastIndex = match.index + token.length;
  }
  if (lastIndex < text.length) nodes.push(text.slice(lastIndex));
  return nodes;
}

type Block =
  | { kind: "h1"; text: string }
  | { kind: "h2"; text: string; id: string }
  | { kind: "h3"; text: string }
  | { kind: "h4"; text: string }
  | { kind: "p"; text: string }
  | { kind: "ul"; items: string[] }
  | { kind: "quote"; text: string }
  | { kind: "table"; rows: string[][] }
  | { kind: "image"; alt: string; src: string }
  | { kind: "hr" };

function parseMarkdown(markdown: string): Block[] {
  const lines = markdown.split("\n");
  const blocks: Block[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();
    if (!trimmed) {
      i += 1;
      continue;
    }
    if (trimmed.startsWith("|")) {
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith("|")) {
        const cells = lines[i]
          .trim()
          .replace(/^\|/, "")
          .replace(/\|$/, "")
          .split("|")
          .map((cell) => cell.trim());
        if (!cells.every((cell) => /^:?-{2,}:?$/.test(cell))) rows.push(cells);
        i += 1;
      }
      blocks.push({ kind: "table", rows });
      continue;
    }
    const imageMatch = /^!\[([^\]]*)\]\(([^)]+)\)$/.exec(trimmed);
    if (imageMatch) {
      blocks.push({ kind: "image", alt: imageMatch[1], src: imageMatch[2] });
      i += 1;
      continue;
    }
    if (trimmed.startsWith("### ")) {
      blocks.push({ kind: "h3", text: trimmed.slice(4) });
      i += 1;
      continue;
    }
    if (trimmed.startsWith("#### ")) {
      blocks.push({ kind: "h4", text: trimmed.slice(5) });
      i += 1;
      continue;
    }
    if (trimmed.startsWith("## ")) {
      const text = trimmed.slice(3);
      blocks.push({ kind: "h2", text, id: slugify(text) });
      i += 1;
      continue;
    }
    if (trimmed.startsWith("# ")) {
      blocks.push({ kind: "h1", text: trimmed.slice(2) });
      i += 1;
      continue;
    }
    if (trimmed.startsWith("> ")) {
      const parts: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith("> ")) {
        parts.push(lines[i].trim().slice(2));
        i += 1;
      }
      blocks.push({ kind: "quote", text: parts.join(" ") });
      continue;
    }
    if (trimmed.startsWith("- ")) {
      const items: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith("- ")) {
        items.push(lines[i].trim().slice(2));
        i += 1;
      }
      blocks.push({ kind: "ul", items });
      continue;
    }
    if (trimmed === "---") {
      blocks.push({ kind: "hr" });
      i += 1;
      continue;
    }
    // Markdown hard breaks (two trailing spaces) must survive: report metadata
    // blocks rely on them to stay on separate lines.
    let paragraph = trimmed;
    let hardBreak = line.endsWith("  ");
    i += 1;
    while (i < lines.length) {
      const rawNext = lines[i];
      const next = rawNext.trim();
      const startsBlock = ["#", "- ", "> ", "|", "!["].some((prefix) => next.startsWith(prefix));
      if (!next || startsBlock || next === "---") break;
      paragraph += (hardBreak ? "\n" : " ") + next;
      hardBreak = rawNext.endsWith("  ");
      i += 1;
    }
    blocks.push({ kind: "p", text: paragraph });
  }
  return blocks;
}

export function MarkdownReport({ markdown, researchId }: { markdown: string; researchId: number }) {
  const blocks = parseMarkdown(markdown);

  return (
    <article className="space-y-4 text-[13.5px] leading-relaxed text-slate-300">
      {blocks.map((block, index) => {
        const key = `block-${index}`;
        if (block.kind === "h1") {
          return (
            <h1 key={key} className="text-2xl font-semibold tracking-tight text-slate-50">
              {block.text}
            </h1>
          );
        }
        if (block.kind === "h2") {
          return (
            <h2
              key={key}
              id={block.id}
              className="scroll-mt-24 border-b border-white/[0.06] pb-2 pt-5 text-lg font-semibold text-slate-100"
            >
              {block.text}
            </h2>
          );
        }
        if (block.kind === "h3") {
          return (
            <h3 key={key} className="pt-3 text-sm font-semibold text-slate-200">
              {block.text}
            </h3>
          );
        }
        if (block.kind === "h4") {
          return (
            <h4 key={key} className="pt-2 text-xs font-semibold uppercase tracking-wide text-slate-400">
              {block.text}
            </h4>
          );
        }
        if (block.kind === "p") {
          const parts = block.text.split("\n");
          return (
            <p key={key}>
              {parts.map((part, partIndex) => (
                <Fragment key={`${key}-l-${partIndex}`}>
                  {renderInline(part, `${key}-l-${partIndex}`)}
                  {partIndex < parts.length - 1 && <br />}
                </Fragment>
              ))}
            </p>
          );
        }
        if (block.kind === "ul") {
          return (
            <ul key={key} className="space-y-1.5 pl-5">
              {block.items.map((item, itemIndex) => (
                <li key={`${key}-${itemIndex}`} className="list-disc marker:text-slate-600">
                  {renderInline(item, `${key}-${itemIndex}`)}
                </li>
              ))}
            </ul>
          );
        }
        if (block.kind === "quote") {
          return (
            <blockquote
              key={key}
              className="rounded-xl border border-accent/15 bg-accent/[0.06] px-4 py-3 text-xs leading-relaxed text-slate-300"
            >
              {renderInline(block.text, key)}
            </blockquote>
          );
        }
        if (block.kind === "table") {
          const [header, ...rows] = block.rows;
          return (
            <div key={key} className="overflow-x-auto rounded-xl border border-white/[0.06]">
              <table className="w-full min-w-[520px] text-left text-[11.5px]">
                {header && (
                  <thead className="bg-white/[0.04] text-[10px] uppercase tracking-wide text-slate-400">
                    <tr>
                      {header.map((cell, cellIndex) => (
                        <th key={cellIndex} className="px-3 py-2 font-medium">
                          {renderInline(cell, `${key}-h-${cellIndex}`)}
                        </th>
                      ))}
                    </tr>
                  </thead>
                )}
                <tbody className="divide-y divide-white/[0.04]">
                  {rows.map((row, rowIndex) => (
                    <tr key={rowIndex} className="hover:bg-white/[0.02]">
                      {row.map((cell, cellIndex) => (
                        <td key={cellIndex} className="px-3 py-2 align-top text-slate-300">
                          {renderInline(cell, `${key}-${rowIndex}-${cellIndex}`)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        }
        if (block.kind === "image") {
          const filename = block.src.replace(/^charts\//, "");
          return (
            <div key={key} className="pt-1">
              <AuthImage path={`/api/research/${researchId}/charts/${filename}`} alt={block.alt} className="w-full" />
            </div>
          );
        }
        return <hr key={key} className="border-white/[0.06]" />;
      })}
    </article>
  );
}

export function reportHeadings(markdown: string): { text: string; id: string }[] {
  return parseMarkdown(markdown)
    .filter((block): block is Extract<Block, { kind: "h2" }> => block.kind === "h2")
    .map((block) => ({ text: block.text, id: block.id }));
}

export function FragmentList({ items }: { items: { key: string; node: ReactNode }[] }) {
  return (
    <>
      {items.map((item) => (
        <Fragment key={item.key}>{item.node}</Fragment>
      ))}
    </>
  );
}
