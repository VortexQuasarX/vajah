export interface OfflineQueuedTurn {
  id: string;
  caseId: string;
  currentQuestionId?: string | null;
  textInput?: string;
  audioDataUrl?: string;
  createdAt: string;
}

const STORAGE_KEY = "vajah_offline_turns_v1";

function blobToDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => resolve(String(reader.result));
    reader.onerror = reject;
    reader.readAsDataURL(blob);
  });
}

export function dataUrlToBlob(dataUrl: string): Blob {
  const [header, b64] = dataUrl.split(",");
  const mime = header.match(/:(.*?);/)?.[1] || "audio/webm";
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return new Blob([bytes], { type: mime });
}

export function getQueuedTurns(caseId?: string): OfflineQueuedTurn[] {
  if (typeof window === "undefined") return [];
  try {
    const all = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]") as OfflineQueuedTurn[];
    return caseId ? all.filter((t) => t.caseId === caseId) : all;
  } catch {
    return [];
  }
}

export async function enqueueOfflineTurn(params: {
  caseId: string;
  currentQuestionId?: string | null;
  textInput?: string;
  audioBlob?: Blob;
}): Promise<OfflineQueuedTurn> {
  const item: OfflineQueuedTurn = {
    id: crypto.randomUUID(),
    caseId: params.caseId,
    currentQuestionId: params.currentQuestionId,
    textInput: params.textInput,
    audioDataUrl: params.audioBlob ? await blobToDataUrl(params.audioBlob) : undefined,
    createdAt: new Date().toISOString(),
  };
  const current = getQueuedTurns();
  localStorage.setItem(STORAGE_KEY, JSON.stringify([...current, item]));
  return item;
}

export function removeQueuedTurn(id: string) {
  if (typeof window === "undefined") return;
  const remaining = getQueuedTurns().filter((t) => t.id !== id);
  localStorage.setItem(STORAGE_KEY, JSON.stringify(remaining));
}
