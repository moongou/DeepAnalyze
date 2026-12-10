import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { resolvePath } from "../lib/api";

function rewriteUrl(url: string | undefined): string | undefined {
  if (!url) return url;
  if (url.startsWith("/workspace-files/") || url.startsWith("workspace-files/")) {
    return resolvePath(url);
  }
  return url;
}

export function Markdown({ content }: { content: string }) {
  return (
    <div className="markdown-body">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          img: ({ src, alt, ...props }) => (
            <img src={rewriteUrl(src)} alt={alt ?? ""} loading="lazy" {...props} />
          ),
          a: ({ href, children, ...props }) => (
            <a href={rewriteUrl(href)} target="_blank" rel="noreferrer" {...props}>
              {children}
            </a>
          ),
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
