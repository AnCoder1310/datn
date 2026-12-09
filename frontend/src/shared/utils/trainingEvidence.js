export function evidenceMessage(messages, evidence) {
  if (!evidence?.message_id || typeof evidence.quote !== 'string' || !evidence.quote.trim()) return null;
  return messages.find((message) => message.message_id === evidence.message_id
    && typeof message.content === 'string' && message.content.includes(evidence.quote)) || null;
}
