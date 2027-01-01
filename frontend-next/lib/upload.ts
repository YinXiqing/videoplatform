const ALLOWED_VIDEO_EXTENSIONS = ["mp4", "avi", "mkv", "mov", "wmv", "flv"];

export function isAllowedVideoFile(file: File): boolean {
	const extension = file.name.split(".").pop()?.toLowerCase();
	return Boolean(extension && ALLOWED_VIDEO_EXTENSIONS.includes(extension));
}
