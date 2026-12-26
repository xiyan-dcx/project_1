/**
 * Kubernetes 客户端会把整个 HTTP 响应体（含请求头）塞进 `error.message`，
 * 直接写进页面日志会刷屏。这里做两件事：
 *
 * 1. 认出"对象已经不存在"这一类错误——对删除操作来说，那正是我们想要的结果；
 * 2. 把其余错误压成一行可读的摘要。
 */
export interface K8sErrorInfo {
  /** 对象已经不存在（HTTP 404 / NotFound）。 */
  notFound: boolean;
  /** 单行摘要，超过 limit 个字符会被截断。 */
  message: string;
}

export function describeK8sError(error: unknown, limit = 160): K8sErrorInfo {
  const raw = error instanceof Error ? error.message : String(error);

  // 状态体被嵌在一层引号里，键名实际长成 message\":\" 这样，去掉反斜杠后再配对。
  const flat = raw.replace(/\\/g, '');
  const notFound = /code:\s*404/.test(flat) || /not\s?found/i.test(flat);
  // 外层包装里也有 Message:（HTTP-Code: 404 Message: ...），状态体的 message
  // 永远在后面，所以取最后一次匹配。
  // 捕获值末尾会带上 JSON 值的收尾引号，去掉。
  const statusMessage = [...flat.matchAll(/message"?\s*:\s*"?([^,}]+)/gi)]
    .pop()?.[1]
    ?.trim()
    .replace(/^"|"$/g, '');
  const line = (statusMessage ?? raw.replace(/\s+/g, ' ')).split('\n')[0].trim();

  return {
    notFound,
    message: line.length > limit ? `${line.slice(0, limit)}…` : line,
  };
}
