import { ApiError, request } from '../../../shared/api/client.js';
import { postCopilotStream } from '../../../shared/api/copilotStream.js';

export const salesKnowledgeApi = {
  async getLookupHistory(beforeSeq = null, { signal } = {}) {
    const page = beforeSeq ? `?before_seq=${encodeURIComponent(beforeSeq)}` : '';
    const timeout = AbortSignal.timeout(45000);
    try {
      return await request(`/copilot/knowledge${page}`, {
        signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
      });
    } catch (error) {
      if (timeout.aborted && !signal?.aborted) {
        throw new ApiError('Tải lịch sử quá lâu. Bạn có thể thử tải lại.', 0, null, 'timeout');
      }
      throw error;
    }
  },
  async copilotChatStream(query, callbacks) {
    return postCopilotStream('/api/v1/copilot/knowledge/stream', { query: query.trim() }, callbacks);
  },
};
