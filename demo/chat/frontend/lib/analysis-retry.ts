export interface AnalysisRetryContext {
  readonly scope: string;
  readonly mode: string;
  readonly sourceIds: readonly string[];
  readonly conversationMode?: "analysis" | "chat";
}

export function createAnalysisRetryContext(
  scope: string, mode: string, sourceIds: readonly string[], conversationMode?: "analysis" | "chat",
): AnalysisRetryContext {
  return { scope, mode, sourceIds: [...sourceIds], ...(conversationMode === "chat" ? { conversationMode } : {}) };
}

/** Retry the submitted request settings, even if controls changed during generation. */
export function buildAnalysisRetry(context: AnalysisRetryContext | null, scope: string) {
  if (!context || context.scope !== scope) return null;
  return {
    message: context.conversationMode === 'chat'
      ? '上一次聊天回复中断，请继续回答我上一条问题。仍然只是聊天，不执行分析任务。'
      : '（系统自动续传）上一次分析在模型生成过程中长时间无响应已中断，请基于本会话原始分析目标和已确认的任务清单，从上一次中断的位置继续完成剩余分析，无需重复已经完成的工作。',
    options: {
      bypassSourceSelectionDialog: true, isRetry: true,
      sourceSelectionConfirmed: true,
      confirmedSelectedDbSourceIds: [...context.sourceIds],
      confirmedAnalysisMode: context.mode,
      ...(context.conversationMode === "chat" ? { confirmedConversationMode: "chat" as const } : {}),
    },
  };
}
