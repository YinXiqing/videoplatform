"use client";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { RequireAuth } from "@/components/AuthGuard";
import api from "@/lib/api";
import { isAllowedVideoFile } from "@/lib/upload";
import type { Category } from "@/types";

const MAX_VIDEO_SIZE = 500 * 1024 * 1024;

export default function Upload() {
	const router = useRouter();
	const fileRef = useRef<HTMLInputElement>(null);
	const coverRef = useRef<HTMLInputElement>(null);
	const [form, setForm] = useState({ title: "", description: "", tags: "" });
	const [category, setCategory] = useState("");
	const [categories, setCategories] = useState<Category[]>([]);
	const [videoFile, setVideoFile] = useState<File | null>(null);
	const [coverFile, setCoverFile] = useState<File | null>(null);
	const [coverPreview, setCoverPreview] = useState<string | null>(null);
	const [uploading, setUploading] = useState(false);
	const [progress, setProgress] = useState(0);
	const [uploadPhase, setUploadPhase] = useState<"uploading" | "processing">(
		"uploading",
	);
	const [error, setError] = useState("");
	const [success, setSuccess] = useState(false);
	const [successMessage, setSuccessMessage] = useState("");

	// 上传中离开页面时提醒，避免静默丢失上传
	useEffect(() => {
		if (!uploading) return;
		const warn = (e: BeforeUnloadEvent) => {
			e.preventDefault();
		};
		window.addEventListener("beforeunload", warn);
		return () => window.removeEventListener("beforeunload", warn);
	}, [uploading]);

	useEffect(() => {
		return () => {
			if (coverPreview) URL.revokeObjectURL(coverPreview);
		};
	}, [coverPreview]);

	useEffect(() => {
		api
			.get("/video/categories")
			.then((r) => setCategories(r.data.categories || []))
			.catch(() => {});
	}, []);

	const selectVideo = (f: File) => {
		if (!isAllowedVideoFile(f)) {
			setVideoFile(null);
			if (fileRef.current) fileRef.current.value = "";
			return setError("仅支持 MP4、AVI、MKV、MOV、WMV、FLV 格式");
		}
		if (f.size > MAX_VIDEO_SIZE) {
			setVideoFile(null);
			if (fileRef.current) fileRef.current.value = "";
			return setError("视频文件大小不能超过 500MB");
		}
		setVideoFile(f);
		setError("");
	};

	const handleVideo = (e: React.ChangeEvent<HTMLInputElement>) => {
		const f = e.target.files?.[0];
		if (f) selectVideo(f);
	};

	const handleDrop = (e: React.DragEvent) => {
		e.preventDefault();
		const f = e.dataTransfer.files?.[0];
		if (f) selectVideo(f);
	};

	const handleCover = (e: React.ChangeEvent<HTMLInputElement>) => {
		const f = e.target.files?.[0];
		if (!f) return;
		if (!f.type.startsWith("image/")) return setError("封面必须为图片文件");
		if (f.size > 10 * 1024 * 1024) return setError("封面图片不能超10MB");
		setCoverFile(f);
		setCoverPreview(URL.createObjectURL(f));
		setError("");
	};

	const handleSubmit = async (e: React.FormEvent) => {
		e.preventDefault();
		if (!videoFile) return setError("请选择要上传的视频文件");
		if (!form.title.trim()) return setError("请输入视频标题");
		setUploading(true);
		setProgress(0);
		setUploadPhase("uploading");
		setError("");
		const data = new FormData();
		data.append("video", videoFile);
		data.append("title", form.title);
		data.append("description", form.description);
		data.append("tags", form.tags);
		if (category) data.append("category", category);
		if (coverFile) data.append("cover", coverFile);
		try {
			const res = await api.post("/video/upload", data, {
				headers: { "Content-Type": "multipart/form-data" },
				onUploadProgress: (e) => {
					const isComplete = e.total !== undefined && e.loaded >= e.total;
					setProgress(
						isComplete
							? 100
							: Math.min(Math.round((e.loaded * 100) / (e.total ?? 1)), 99),
					);
					if (isComplete) setUploadPhase("processing");
				},
			});
			setSuccessMessage(
				res.data.video?.transcode_status === "failed"
					? "视频已收到，但转码任务未能启动。请前往“我的视频”重新提交转码。"
					: "视频已上传，正在排队转码并等待管理员审核。",
			);
			setProgress(100);
			setSuccess(true);
		} catch (err: any) {
			setError(err.response?.data?.detail || "上传失败，请重试");
		} finally {
			setUploading(false);
		}
	};

	if (success)
		return (
			<RequireAuth>
				<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f] flex items-center justify-center py-12 px-4">
					<div className="max-w-md w-full text-center">
						<div className="w-20 h-20 bg-green-100 rounded-full flex items-center justify-center mx-auto mb-6">
							<svg
								className="w-10 h-10 text-green-600"
								fill="none"
								stroke="currentColor"
								viewBox="0 0 24 24"
							>
								<path
									strokeLinecap="round"
									strokeLinejoin="round"
									strokeWidth={2}
									d="M5 13l4 4L19 7"
								/>
							</svg>
						</div>
						<h2 className="text-2xl font-bold text-gray-900 dark:text-gray-100 mb-4">
							上传成功！
						</h2>
						<p className="text-gray-600 dark:text-gray-400 mb-6">
							{successMessage}
						</p>
						<button
							onClick={() => router.push("/my-videos")}
							className="bg-primary-600 text-white px-6 py-2 rounded-lg hover:bg-primary-700"
						>
							查看我的视频
						</button>
					</div>
				</div>
			</RequireAuth>
		);

	return (
		<RequireAuth>
			<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f] py-6">
				<div className="max-w-4xl mx-auto px-4 sm:px-6 lg:px-8">
					<div className="mb-6">
						<h1 className="text-2xl font-bold text-gray-900 dark:text-gray-100">
							上传视频
						</h1>
						<p className="text-gray-600 dark:text-gray-400 mt-1">
							分享您的精彩视频内容
						</p>
					</div>
					{error && (
						<div className="bg-red-50 dark:bg-red-900/20 border border-red-200 dark:border-red-800 text-red-700 dark:text-red-400 px-4 py-3 rounded-lg mb-6 text-sm">
							{error}
						</div>
					)}
					<form
						onSubmit={handleSubmit}
						className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm p-6"
					>
						<div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
							<div className="space-y-6">
								<div>
									<label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
										视频文件 <span className="text-red-500">*</span>
									</label>
									{!videoFile ? (
										<label
											htmlFor="video-file"
											onDrop={handleDrop}
											onDragOver={(e) => e.preventDefault()}
											className="block border-2 border-dashed border-gray-300 dark:border-gray-600 rounded-lg p-8 text-center cursor-pointer hover:border-primary-500 hover:bg-primary-50 dark:hover:bg-primary-900/10 transition-colors"
										>
											<svg
												className="w-12 h-12 text-gray-400 dark:text-gray-500 mx-auto mb-4"
												fill="none"
												stroke="currentColor"
												viewBox="0 0 24 24"
											>
												<path
													strokeLinecap="round"
													strokeLinejoin="round"
													strokeWidth={2}
													d="M15 10l4.553-2.276A1 1 0 0121 8.618v6.764a1 1 0 01-1.447.894L15 14M5 18h8a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z"
												/>
											</svg>
											<p className="text-gray-600 dark:text-gray-400 mb-1 font-medium">
												拖拽视频到此处，或点击选择
											</p>
											<p className="text-sm text-gray-400 dark:text-gray-500">
												支持 MP4、AVI、MKV、MOV、WMV、FLV，最大 500MB
											</p>
										</label>
									) : (
										<div className="border rounded-lg p-4 flex items-center space-x-4">
											<div className="flex-1 min-w-0">
												<p className="font-medium text-gray-900 dark:text-gray-100 truncate">
													{videoFile.name}
												</p>
												<p className="text-sm text-gray-500 dark:text-gray-400">
													{(videoFile.size / 1024 / 1024).toFixed(2)} MB
												</p>
											</div>
											<button
												type="button"
												onClick={() => {
													setVideoFile(null);
													if (fileRef.current) fileRef.current.value = "";
												}}
												className="text-red-500 hover:text-red-700"
											>
												<svg
													className="w-5 h-5"
													fill="none"
													stroke="currentColor"
													viewBox="0 0 24 24"
												>
													<path
														strokeLinecap="round"
														strokeLinejoin="round"
														strokeWidth={2}
														d="M6 18L18 6M6 6l12 12"
													/>
												</svg>
											</button>
										</div>
									)}
									<input
										ref={fileRef}
										id="video-file"
										type="file"
										accept=".mp4,.avi,.mkv,.mov,.wmv,.flv"
										onChange={handleVideo}
										className="sr-only"
									/>
								</div>
								<div>
									<label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-2">
										封面图片{" "}
										<span className="text-gray-400 dark:text-gray-500">
											(可选)
										</span>
									</label>
									{!coverFile ? (
										<label
											htmlFor="cover-file"
											className="block border-2 border-dashed border-gray-300 dark:border-gray-600 rounded-lg p-6 text-center cursor-pointer hover:border-primary-500 hover:bg-primary-50 transition-colors"
										>
											<p className="text-sm text-gray-600 dark:text-gray-400">
												点击选择封面图片
											</p>
										</label>
									) : (
										<div className="border rounded-lg p-4 flex items-center space-x-4">
											{coverPreview && (
												<img
													src={coverPreview}
													alt="cover"
													className="w-16 h-16 object-cover rounded-lg flex-shrink-0"
												/>
											)}
											<div className="flex-1">
												<p className="font-medium text-gray-900 dark:text-gray-100">
													{coverFile.name}
												</p>
											</div>
											<button
												type="button"
												onClick={() => {
													setCoverFile(null);
													setCoverPreview(null);
													if (coverRef.current) coverRef.current.value = "";
												}}
												className="text-red-500 hover:text-red-700"
											>
												<svg
													className="w-5 h-5"
													fill="none"
													stroke="currentColor"
													viewBox="0 0 24 24"
												>
													<path
														strokeLinecap="round"
														strokeLinejoin="round"
														strokeWidth={2}
														d="M6 18L18 6M6 6l12 12"
													/>
												</svg>
											</button>
										</div>
									)}
									<input
										ref={coverRef}
										id="cover-file"
										type="file"
										accept="image/*"
										onChange={handleCover}
										className="sr-only"
									/>
								</div>
							</div>
							<div className="space-y-4">
								<div>
									<label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
										分类
									</label>
									<select
										value={category}
										onChange={(e) => setCategory(e.target.value)}
										className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100"
									>
										<option value="">未分类</option>
										{categories.map((c) => (
											<option key={c.id} value={c.slug}>
												{c.name}
											</option>
										))}
									</select>
								</div>
								{(
									[
										{
											name: "title",
											label: "视频标题 *",
											type: "text",
											placeholder: "请输入视频标题",
											required: true,
										},
										{
											name: "tags",
											label: "标签",
											type: "text",
											placeholder: "输入标签，用逗号分隔",
											required: false,
										},
									] as const
								).map((f) => (
									<div key={f.name}>
										<label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
											{f.label}
										</label>
										<input
											type={f.type}
											value={form[f.name]}
											onChange={(e) =>
												setForm({ ...form, [f.name]: e.target.value })
											}
											required={f.required}
											className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100 dark:focus:ring-primary-400 dark:bg-[#2a2a2a] dark:text-gray-100 dark:placeholder-gray-500"
											placeholder={f.placeholder}
										/>
									</div>
								))}
								<div>
									<label className="block text-sm font-medium text-gray-700 dark:text-gray-300 mb-1">
										视频简介
									</label>
									<textarea
										rows={4}
										value={form.description}
										onChange={(e) =>
											setForm({ ...form, description: e.target.value })
										}
										className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100 dark:focus:ring-primary-400 resize-none"
										placeholder="请输入视频简介（可选）"
									/>
								</div>
							</div>
						</div>
						{uploading && (
							<div className="mt-6">
								<div className="flex justify-between text-sm text-gray-600 dark:text-gray-400 mb-1">
									<span>
										{uploadPhase === "uploading"
											? "正在上传视频..."
											: "上传完成，正在校验并创建任务..."}
									</span>
									<span>{progress}%</span>
								</div>
								<div className="w-full bg-gray-200 dark:bg-[#333] rounded-full h-2">
									<div
										className="bg-primary-600 h-2 rounded-full transition-all duration-300"
										style={{ width: `${progress}%` }}
									/>
								</div>
							</div>
						)}
						<div className="flex justify-end space-x-4 mt-6 pt-6 border-t border-gray-200 dark:border-gray-700">
							<button
								type="button"
								onClick={() => router.push("/my-videos")}
								disabled={uploading}
								className="px-6 py-2 border border-gray-300 dark:border-gray-600 text-gray-700 dark:text-gray-300 rounded-lg hover:bg-gray-50 dark:hover:bg-gray-800 disabled:opacity-50 disabled:cursor-not-allowed"
							>
								取消
							</button>
							<button
								type="submit"
								disabled={uploading || !videoFile}
								className="px-8 py-2 bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed"
							>
								{uploading ? "上传中..." : "上传视频"}
							</button>
						</div>
					</form>
				</div>
			</div>
		</RequireAuth>
	);
}
