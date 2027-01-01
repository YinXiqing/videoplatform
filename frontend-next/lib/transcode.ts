import type { TranscodeStatus } from "@/types";

export function getTranscodeLabel(
	status: TranscodeStatus,
	progress: number,
): string | null {
	switch (status) {
		case "queued":
			return "等待转码";
		case "processing":
			return progress > 0 ? `转码中 ${progress}%` : "正在转码";
		case "failed":
			return "转码失败";
		default:
			return null;
	}
}
