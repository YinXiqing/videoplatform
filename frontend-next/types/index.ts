export interface User {
	id: number;
	username: string;
	email: string;
	role: "user" | "admin";
	is_active: boolean;
	avatar?: string | null;
	created_at: string;
}

export type TranscodeStatus =
	| "not_required"
	| "queued"
	| "processing"
	| "ready"
	| "failed";

export interface Video {
	id: number;
	title: string;
	description: string | null;
	tags: string[];
	filename: string;
	cover_image: string | null;
	file_size: number | null;
	duration: number | null;
	status: "pending" | "approved" | "rejected";
	view_count: number;
	user_id: number;
	author: string | null;
	category_id: number | null;
	category: string | null;
	category_name: string | null;
	source_url: string | null;
	video_url: string | null;
	page_url: string | null;
	hls_ready: boolean;
	transcode_progress: number;
	transcode_status: TranscodeStatus;
	transcode_error: string | null;
	width?: number;
	height?: number;
	orientation?: "landscape" | "portrait" | null;
	created_at: string;
}

export interface Category {
	id: number;
	name: string;
	slug: string;
	description: string | null;
	video_count?: number;
	created_at: string;
}

export interface Comment {
	id: number;
	video_id: number;
	user_id: number;
	parent_id: number | null;
	author: string;
	content: string;
	is_deleted: boolean;
	created_at: string;
}

export interface Report {
	id: number;
	video_id: number;
	video_title: string | null;
	video_status: string | null;
	reporter: string | null;
	reason: string;
	detail: string | null;
	status: "pending" | "resolved" | "dismissed";
	created_at: string;
	resolved_at: string | null;
}

export interface ScrapedVideo {
	id: number;
	source_url: string;
	title: string | null;
	description: string | null;
	cover_url: string | null;
	video_url: string | null;
	tags: string | null;
	scraped_at: string | null;
	status: string;
	duration: number;
	download_status: "none" | "downloading" | "done" | "failed";
	download_progress: number;
	pipeline_state?: string;
	error_code?: string | null;
	error_message?: string | null;
	local_filename: string | null;
	is_m3u8: boolean;
	video_id: number | null;
	resolution?: string | null;
}

export interface PaginatedResponse<T> {
	total: number;
	pages: number;
	current_page: number;
	per_page: number;
	items?: T[];
}

export interface AuthContextType {
	user: User | null;
	loading: boolean;
	login: (
		username: string,
		password: string,
	) => Promise<{ success: boolean; error?: string }>;
	register: (
		username: string,
		email: string,
		password: string,
	) => Promise<{ success: boolean; error?: string }>;
	logout: () => void;
	updateProfile: (
		data: Partial<Pick<User, "email">> & { password?: string },
	) => Promise<{ success: boolean; error?: string }>;
	isAdmin: () => boolean;
	isAuthenticated: boolean;
}
