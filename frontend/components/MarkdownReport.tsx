"use client";

import { Fragment, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { ChevronDown } from "lucide-react";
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
      <div className="flex h-32 items-center justify-center rounded-lg border border-dashed border-white/10 text-[11px] text-slate-500">
        Figure unavailable
      </div>
    );
  }
  if (!src) {
    return <div className={`animate-pulse rounded-lg bg-white/[0.04] ${className}`} style={{ minHeight: 180 }} />;
  }
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={src} alt={alt} className={`rounded-lg border border-white/[0.06] bg-white ${className}`} />;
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

export type Block =
  | { kind: "h1"; text: string }
  | { kind: "h2"; text: string; id: string }
  | { kind: "h3"; text: string; id: string }
  | { kind: "h4"; text: string }
  | { kind: "p"; text: string }
  | { kind: "ul"; items: string[] }
  | { kind: "ol"; items: string[] }
  | { kind: "quote"; text: string }
  | { kind: "table"; rows: string[][] }
  | { kind: "image"; alt: string; src: string }
  | { kind: "hr" };

export function parseMarkdown(markdown: string): Block[] {
  const lines = markdown.split("\n");
  const blocks: Block[] = [];
  const usedIds = new Map<string, number>();
  let i = 0;

  const headingId = (text: string) => {
    const base = slugify(text) || "section";
    const seen = usedIds.get(base) ?? 0;
    usedIds.set(base, seen + 1);
    return seen ? `${base}-${seen + 1}` : base;
  };

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();
    if (!trimmed) {
      i += 1;
      continue;
    }
    if (trimmed.startsWith("<!--")) {
      while (i < lines.length && !lines[i].includes("-->")) i += 1;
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
    if (trimmed.startsWith("#### ")) {
      blocks.push({ kind: "h4", text: trimmed.slice(5) });
      i += 1;
      continue;
    }
    if (trimmed.startsWith("### ")) {
      const text = trimmed.slice(4);
      blocks.push({ kind: "h3", text, id: headingId(text) });
      i += 1;
      continue;
    }
    if (trimmed.startsWith("## ")) {
      const text = trimmed.slice(3);
      blocks.push({ kind: "h2", text, id: headingId(text) });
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
    if (/^\d+\.\s/.test(trimmed)) {
      const items: string[] = [];
      while (i < lines.length && /^\d+\.\s/.test(lines[i].trim())) {
        items.push(lines[i].trim().replace(/^\d+\.\s+/, ""));
        i += 1;
      }
      blocks.push({ kind: "ol", items });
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
      const startsBlock =
        ["#", "- ", "> ", "|", "!["].some((prefix) => next.startsWith(prefix)) || /^\d+\.\s/.test(next);
      if (!next || startsBlock || next === "---" || next.startsWith("<!--")) break;
      paragraph += (hardBreak ? "\n" : " ") + next;
      hardBreak = rawNext.endsWith("  ");
      i += 1;
    }
    blocks.push({ kind: "p", text: paragraph });
  }
  return blocks;
}

export function blockText(block: Block): string {
  if (block.kind === "p" || block.kind === "quote" || block.kind === "h1" || block.kind === "h2" || block.kind === "h3" || block.kind === "h4") {
    return block.text;
  }
  if (block.kind === "ul" || block.kind === "ol") return block.items.join(" ");
  if (block.kind === "table") return block.rows.flat().join(" ");
  if (block.kind === "image") return block.alt;
  return "";
}

export function plainText(value: string): string {
  return value
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/\*\*|__|\*|`/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

export function reportHeadings(markdown: string): { text: string; id: string; level: number }[] {
  return parseMarkdown(markdown)
    .filter((block): block is Extract<Block, { kind: "h2" } | { kind: "h3" }> => block.kind === "h2" || block.kind === "h3")
    .map((block) => ({ text: block.text, id: block.id, level: block.kind === "h2" ? 0 : 1 }));
}

export interface ReportMatch {
  snippet: string;
  heading: string;
  anchor: string;
}

export function searchReport(markdown: string, query: string): ReportMatch[] {
  const term = query.trim().toLowerCase();
  if (term.length < 2) return [];
  const blocks = parseMarkdown(markdown);
  const matches: ReportMatch[] = [];
  let heading = "";
  let anchor = "";
  blocks.forEach((block) => {
    if (block.kind === "h2" || block.kind === "h3") {
      heading = plainText(block.text);
      anchor = block.id;
    }
    // The cover block precedes the first heading and is already summarised in
    // the report header, so it is not a search destination.
    if (!heading) return;
    const text = plainText(blockText(block));
    const position = text.toLowerCase().indexOf(term);
    if (position === -1 || block.kind === "table") return;
    const start = Math.max(0, position - 50);
    matches.push({
      snippet: `${start > 0 ? "…" : ""}${text.slice(start, start + 150)}${text.length > start + 150 ? "…" : ""}`,
      heading,
      anchor,
    });
  });
  return matches.slice(0, 12);
}

type Section = {
  heading: { block: Extract<Block, { kind: "h2" }>; index: number };
  blocks: { block: Block; index: number }[];
  collapsible: boolean;
};

function groupSections(blocks: Block[]): Section[] {
  const sections: Section[] = [];
  blocks.forEach((block, index) => {
    if (block.kind === "h2") {
      sections.push({
        heading: { block, index },
        blocks: [],
        collapsible: /^(3\.|10\.)/.test(block.text) || /methodology|appendices/i.test(block.text),
      });
    } else if (sections.length) {
      sections[sections.length - 1].blocks.push({ block, index });
    }
  });
  return sections;
}

function isPublicationTable(rows: string[][]): boolean {
  if (!rows.length) return false;
  const [header] = rows;
  return header.length === 3 && header[0].trim() === "#" && /publication/i.test(header[1] ?? "");
}

function splitBold(cell: string): { title: string; rest: string } {
  const match = /^\*\*(.+?)\*\*\s*(.*)$/.exec(cell);
  if (!match) return { title: cell, rest: "" };
  return { title: match[1], rest: match[2] };
}

function PublicationCard({ row, index }: { row: string[]; index: number }) {
  const { title, rest } = splitBold(row[1] ?? "");
  const doiCell = row[2] ?? "";
  const doi = /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/.exec(doiCell);
  const abstractAvailable = /abstract available/i.test(rest) && !/unavailable/i.test(rest);
  const meta = rest
    .replace(/\s*Abstract (un)?available( at source)?\./i, "")
    .replace(/\s*\.\s*$/, "")
    .replace(/^\s*—\s*/, "")
    .trim();
  return (
    <li className="rounded-xl border border-white/[0.06] bg-white/[0.015] px-4 py-3.5">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 shrink-0 font-mono text-[11px] tabular-nums text-slate-500">
          {row[0] || index + 1}
        </span>
        <div className="min-w-0">
          <p className="text-[13px] font-medium leading-snug text-slate-100">{title}</p>
          {meta && <p className="mt-1 text-[11.5px] leading-relaxed text-slate-400">{meta}</p>}
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] ring-1 ring-inset ${
                abstractAvailable
                  ? "bg-mint/10 text-mint ring-mint/25"
                  : "bg-amber-400/10 text-amber-300 ring-amber-400/25"
              }`}
            >
              {abstractAvailable ? "Abstract available" : "Metadata only"}
            </span>
            {doi && (
              <a
                href={doi[2]}
                target="_blank"
                rel="noreferrer noopener"
                className="text-[11px] text-accent-soft underline decoration-accent/30 underline-offset-2 hover:decoration-accent"
              >
                DOI {doi[1]}
              </a>
            )}
          </div>
        </div>
      </div>
    </li>
  );
}

function TableBlock({ rows, idPrefix }: { rows: string[][]; idPrefix: string }) {
  if (isPublicationTable(rows)) {
    return (
      <ul className="space-y-2.5">
        {rows.slice(1).map((row, rowIndex) => (
          <PublicationCard key={`${idPrefix}-pub-${rowIndex}`} row={row} index={rowIndex} />
        ))}
      </ul>
    );
  }
  const [header, ...body] = rows;
  return (
    <div className="report-table overflow-x-auto rounded-lg border border-white/[0.06]">
      <table className="w-full min-w-[520px] border-collapse text-left text-[11.5px]">
        {header && (
          <thead className="bg-white/[0.04] text-[10px] uppercase tracking-wide text-slate-400">
            <tr>
              {header.map((cell, cellIndex) => (
                <th key={cellIndex} className="px-3 py-2 font-medium align-bottom">
                  {renderInline(cell, `${idPrefix}-h-${cellIndex}`)}
                </th>
              ))}
            </tr>
          </thead>
        )}
        <tbody className="divide-y divide-white/[0.04]">
          {body.map((row, rowIndex) => (
            <tr key={rowIndex} className="hover:bg-white/[0.02]">
              {row.map((cell, cellIndex) => (
                <td key={cellIndex} className="px-3 py-2 align-top text-slate-300">
                  {renderInline(cell, `${idPrefix}-${rowIndex}-${cellIndex}`)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function renderBlock(block: Block, index: number, researchId: number): ReactNode {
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
        className="scroll-mt-24 border-b border-white/[0.06] pb-2 pt-6 text-lg font-semibold text-slate-100"
      >
        {block.text}
      </h2>
    );
  }
  if (block.kind === "h3") {
    return (
      <h3 key={key} id={block.id} className="scroll-mt-24 pt-4 text-sm font-semibold text-slate-200">
        {block.text}
      </h3>
    );
  }
  if (block.kind === "h4") {
    return (
      <h4 key={key} className="pt-3 text-xs font-semibold uppercase tracking-wide text-slate-400">
        {block.text}
      </h4>
    );
  }
  if (block.kind === "p") {
    const parts = block.text.split("\n");
    const isCaption = /^\*(Table|Figure)\s+\d+\./.test(block.text);
    return (
      <p key={key} className={isCaption ? "text-[11px] italic leading-relaxed text-slate-500" : "text-slate-300"}>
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
  if (block.kind === "ol") {
    return (
      <ol key={key} className="space-y-2.5">
        {block.items.map((item, itemIndex) => (
          <li key={`${key}-${itemIndex}`} className="report-reference">
            {renderInline(item, `${key}-${itemIndex}`)}
          </li>
        ))}
      </ol>
    );
  }
  if (block.kind === "quote") {
    return (
      <blockquote
        key={key}
        className="rounded-lg border-l-2 border-accent/50 bg-white/[0.02] px-4 py-3 text-xs leading-relaxed text-slate-300"
      >
        {renderInline(block.text, key)}
      </blockquote>
    );
  }
  if (block.kind === "table") {
    return <TableBlock key={key} rows={block.rows} idPrefix={key} />;
  }
  if (block.kind === "image") {
    const filename = block.src.replace(/^charts\//, "");
    return (
      <figure key={key} className="pt-1">
        <AuthImage path={`/api/research/${researchId}/charts/${filename}`} alt={block.alt} className="mx-auto w-full max-w-3xl" />
      </figure>
    );
  }
  return <hr key={key} className="border-white/[0.06]" />;
}

export function MarkdownReport({ markdown, researchId }: { markdown: string; researchId: number }) {
  const blocks = useMemo(() => parseMarkdown(markdown), [markdown]);
  const sections = useMemo(() => groupSections(blocks), [blocks]);
  const firstHeadingIndex = blocks.findIndex((block) => block.kind === "h2");
  const coverBlocks = firstHeadingIndex === -1 ? blocks : blocks.slice(0, firstHeadingIndex);

  useEffect(() => {
    // Printing should reveal collapsed chapters rather than hiding report content.
    const open = () => document.querySelectorAll<HTMLDetailsElement>("details[data-report-section]").forEach((el) => (el.open = true));
    window.addEventListener("beforeprint", open);
    return () => window.removeEventListener("beforeprint", open);
  }, []);

  return (
    <article className="report-body space-y-3.5 text-[13.5px] leading-relaxed text-slate-300">
      {coverBlocks.length > 0 && <ReportCover blocks={coverBlocks} />}
      {sections.map((section) => {
        const heading = renderBlock(section.heading.block, section.heading.index, researchId);
        const content = (
          <div className="space-y-3.5 pt-3">
            {section.blocks.map(({ block, index }) => renderBlock(block, index, researchId))}
          </div>
        );
        if (!section.collapsible) {
          return (
            <Fragment key={section.heading.block.id}>
              {heading}
              {content}
            </Fragment>
          );
        }
        return (
          <details
            key={section.heading.block.id}
            data-report-section
            open={!/appendices/i.test(section.heading.block.text)}
            className="report-section group border-b border-white/[0.05] pb-2"
          >
            <summary className="flex cursor-pointer list-none items-center justify-between gap-3 border-b border-white/[0.06] pb-2 pt-6">
              <span id={section.heading.block.id} className="scroll-mt-24 text-lg font-semibold text-slate-100">
                {section.heading.block.text}
              </span>
              <ChevronDown size={16} className="shrink-0 text-slate-500 transition group-open:rotate-180" />
            </summary>
            {content}
          </details>
        );
      })}
    </article>
  );
}

function ReportCover({ blocks }: { blocks: Block[] }) {
  const title = blocks.find((block) => block.kind === "h1");
  const meta = blocks.find((block): block is Extract<Block, { kind: "p" }> => block.kind === "p");
  const notice = blocks.find((block): block is Extract<Block, { kind: "quote" }> => block.kind === "quote");
  const fields: { label: string; value: string }[] = [];
  if (meta) {
    meta.text.split("\n").forEach((line) => {
      const match = /^\*\*(.+?):\*\*\s*(.*)$/.exec(line.trim());
      if (match) fields.push({ label: match[1], value: match[2] });
    });
  }
  const status = fields.find((field) => /status/i.test(field.label))?.value ?? "";
  const provisional = /provisional|pending/i.test(status);
  const question = fields.find((field) => /question/i.test(field.label))?.value;
  const identity = fields.filter((field) => !/question|status/i.test(field.label));

  return (
    <header className="border-b border-white/[0.08] pb-6">
      <p className="text-[10px] font-medium uppercase tracking-[0.22em] text-slate-500">
        Aperture · Scientific Research Platform
      </p>
      <h1 className="mt-3 text-[26px] font-semibold leading-tight tracking-tight text-slate-50">
        {title?.kind === "h1" ? title.text : "Research report"}
      </h1>
      {question && (
        <p className="mt-3 max-w-3xl text-[15px] italic leading-relaxed text-slate-400">{plainText(question)}</p>
      )}
      <div className="mt-5 flex flex-wrap items-center gap-2">
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[10.5px] font-medium ring-1 ring-inset ${
            provisional
              ? "bg-amber-400/10 text-amber-300 ring-amber-400/25"
              : "bg-mint/10 text-mint ring-mint/25"
          }`}
        >
          {plainText(status) || "Report status unavailable"}
        </span>
      </div>
      <dl className="mt-5 grid gap-x-8 gap-y-2 border-t border-white/[0.06] pt-4 text-[11.5px] sm:grid-cols-2 lg:grid-cols-3">
        {identity.map((field) => (
          <div key={field.label} className="flex min-w-0 items-baseline gap-2">
            <dt className="shrink-0 text-[10px] uppercase tracking-[0.14em] text-slate-500">{field.label}</dt>
            <dd className="min-w-0 flex-1 break-words leading-snug text-slate-300" title={field.value}>{field.value}</dd>
          </div>
        ))}
      </dl>
      {notice && (
        <p className="mt-5 border-l-2 border-accent/40 pl-3 text-[11px] leading-relaxed text-slate-500">
          {renderInline(notice.text, "cover-notice")}
        </p>
      )}
    </header>
  );
}
