/** 业务知识导入结果的提示文字。解析失败由接口直接报错，这里只描述导入成功的三种状态。 */

export interface ImportNotice {
  text: string;
  /** 有需要用户留意的解析提示，或没有解析出任何条目时为 true。 */
  warn: boolean;
}

const MAX_WARNINGS_SHOWN = 3;
const MAX_WARNING_CHARS = 80;

function clip(text: string): string {
  return text.length > MAX_WARNING_CHARS ? `${text.slice(0, MAX_WARNING_CHARS)}…` : text;
}

export function importNotice(file: string, result: Record<string, unknown>): ImportNotice {
  const entries = Number(result.entry_count ?? 0);
  const warnings = (Array.isArray(result.warnings) ? result.warnings : [])
    .map((item) => clip(String(item ?? "")))
    .filter(Boolean);
  let head: string;
  let warn = false;
  if (result.status === "imported" || result.status === "updated") {
    const verb = result.status === "imported" ? "已导入" : "已更新";
    const replaced = result.status === "updated" ? "，同名旧内容已替换" : "";
    head = `${verb} ${file}：${entries} 条${replaced}。`;
    if (entries === 0) {
      head = `${verb} ${file}，但没有解析出任何条目，请检查文件内容。`;
      warn = true;
    }
  } else {
    head = `${file} 内容没有变化，未重复导入。`;
  }
  if (!warnings.length) return { text: head, warn };
  const shown = warnings.slice(0, MAX_WARNINGS_SHOWN).join("；");
  const rest = warnings.length > MAX_WARNINGS_SHOWN ? ` 等 ${warnings.length} 条` : "";
  return { text: `${head}解析提示：${shown}${rest}。`, warn: true };
}
