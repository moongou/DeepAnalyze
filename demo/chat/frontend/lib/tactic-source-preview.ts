import { z } from 'zod';

const extractedTextPreviewSchema = z.object({
  preview_kind: z.literal('extracted_text'),
  filename: z.string(),
  coverage: z.string(),
  segments: z.array(z.object({ anchor: z.string(), text: z.string() })),
});

export type ExtractedTextPreview = z.infer<typeof extractedTextPreviewSchema>;

export function parseExtractedTextPreview(value: unknown): ExtractedTextPreview {
  const result = extractedTextPreviewSchema.safeParse(value);
  if (!result.success) throw new Error('来源正文预览格式异常，请重试或下载原文。');
  return result.data;
}

export const TACTIC_SOURCE_ACCEPT = '.pdf,.docx,.doc,.rtf,.ppt,.pptx,.xls,.xlsx,.odt,.ods,.odp,.txt,.md,.csv,.tsv,.html,.htm,.xhtml,.ofd,.eid';
