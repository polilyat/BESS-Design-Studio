import type { ChatAttachment } from './contracts';

const MiB = 1024 * 1024;
export const maxAttachments = 4;
export const attachmentAccept = '.png,.jpg,.jpeg,.webp,.mp4,.mov,.webm,.pdf,.docx,.txt,.md,.csv,.json,.step,.stp';

export function validateAttachments(existing: File[], incoming: File[]) {
  const total = [...existing, ...incoming];
  if (total.length > maxAttachments) return 'Mỗi tin nhắn có thể gửi tối đa 4 tệp.';
  if (incoming.some((file) => file.size === 0)) return 'Có tệp rỗng trong danh sách.';
  const extensions = attachmentAccept.split(',');
  if (incoming.some((file) => !extensions.some((extension) => file.name.toLowerCase().endsWith(extension)))) {
    return 'Có tệp ngoài các định dạng hỗ trợ: PNG, JPEG, WebP, MP4, MOV, WebM, PDF, DOCX, TXT, Markdown, CSV, JSON, STEP.';
  }
  if (incoming.some((file) => /\.st(ep|p)$/i.test(file.name) && file.size > 16 * MiB)) return 'Mỗi tệp STEP tối đa 16 MiB.';
  if (incoming.some((file) => file.size > 20 * MiB) || total.reduce((sum, file) => sum + file.size, 0) > 25 * MiB) {
    return 'Mỗi tệp tối đa 20 MiB và tổng dung lượng tối đa 25 MiB.';
  }
  return '';
}

export async function readAttachments(files: File[]): Promise<ChatAttachment[]> {
  return Promise.all(files.map((file) => new Promise<ChatAttachment>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = reader.onabort = () => reject(reader.error);
    reader.onload = () => resolve({ name: file.name, mime: file.type || 'application/octet-stream',
      dataBase64: String(reader.result).split(',')[1] });
    reader.readAsDataURL(file);
  })));
}
