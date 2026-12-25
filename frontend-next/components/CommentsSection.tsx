"use client";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import ConfirmDialog from "@/components/ConfirmDialog";
import { useAuth } from "@/contexts/AuthContext";
import api from "@/lib/api";
import type { Comment } from "@/types";

const PER_PAGE = 20;

function timeAgo(iso: string) {
	const diff = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
	if (diff < 60) return "刚刚";
	if (diff < 3600) return `${Math.floor(diff / 60)} 分钟前`;
	if (diff < 86400) return `${Math.floor(diff / 3600)} 小时前`;
	if (diff < 86400 * 30) return `${Math.floor(diff / 86400)} 天前`;
	return iso.slice(0, 10);
}

export default function CommentsSection({ videoId }: { videoId: number }) {
	const { user, isAdmin } = useAuth();
	const router = useRouter();
	const [comments, setComments] = useState<Comment[]>([]);
	const [total, setTotal] = useState(0);
	const [page, setPage] = useState(1);
	const [loadingMore, setLoadingMore] = useState(false);
	const [content, setContent] = useState("");
	const [replyTo, setReplyTo] = useState<Comment | null>(null);
	const [submitting, setSubmitting] = useState(false);
	const [error, setError] = useState("");
	const [loading, setLoading] = useState(true);
	const [loadError, setLoadError] = useState(false);
	const [confirmDel, setConfirmDel] = useState<Comment | null>(null);
	const textareaRef = useRef<HTMLTextAreaElement>(null);

	const load = useCallback(async () => {
		setLoading(true);
		setLoadError(false);
		try {
			const res = await api.get(`/video/comments/${videoId}`, {
				params: { page: 1, per_page: PER_PAGE },
			});
			setComments(res.data.comments || []);
			setTotal(res.data.total || 0);
			setPage(1);
		} catch {
			setLoadError(true);
		} finally {
			setLoading(false);
		}
	}, [videoId]);

	useEffect(() => {
		load();
	}, [load]);

	const loadMore = async () => {
		setLoadingMore(true);
		try {
			const next = page + 1;
			const res = await api.get(`/video/comments/${videoId}`, {
				params: { page: next, per_page: PER_PAGE },
			});
			setComments((prev) => [...prev, ...(res.data.comments || [])]);
			setPage(next);
		} catch {
			setError("加载更多评论失败");
		} finally {
			setLoadingMore(false);
		}
	};

	// 回复模式时聚焦输入框
	useEffect(() => {
		if (replyTo) textareaRef.current?.focus();
	}, [replyTo]);

	const submit = async () => {
		if (!content.trim()) return setError("请输入评论内容");
		setSubmitting(true);
		setError("");
		try {
			const res = await api.post(`/video/comments/${videoId}`, {
				content: content.trim(),
				parent_id: replyTo?.id ?? null,
			});
			// 乐观更新：新评论直接插入列表头部，无需重新拉取
			setComments((prev) => [res.data.comment, ...prev]);
			setTotal((t) => t + 1);
			setContent("");
			setReplyTo(null);
		} catch (e: any) {
			setError(e.response?.data?.detail || "评论失败，请重试");
		} finally {
			setSubmitting(false);
		}
	};

	const remove = async () => {
		if (!confirmDel) return;
		try {
			await api.delete(`/video/comments/${confirmDel.id}`);
			setConfirmDel(null);
			await load();
		} catch {
			setError("删除失败");
		}
	};

	const topLevel = comments.filter((c) => !c.parent_id);
	const repliesOf = (id: number) => comments.filter((c) => c.parent_id === id);
	const hasMore = comments.length < total;

	const renderComment = (c: Comment, isReply: boolean) => (
		<div key={c.id} className={`flex gap-3 ${isReply ? "ml-10 mt-3" : "mt-4"}`}>
			<div className="w-8 h-8 bg-primary-100 dark:bg-primary-900/30 rounded-full flex items-center justify-center shrink-0">
				<span className="text-sm font-semibold text-primary-700 dark:text-primary-400">
					{(c.author || "U").charAt(0).toUpperCase()}
				</span>
			</div>
			<div className="flex-1 min-w-0">
				<div className="flex items-center gap-2">
					<span className="text-sm font-medium text-gray-900 dark:text-gray-100">
						{c.author || "已注销"}
					</span>
					<span className="text-xs text-gray-400 dark:text-gray-500">
						{timeAgo(c.created_at)}
					</span>
					{(user?.id === c.user_id || isAdmin()) && (
						<button
							type="button"
							onClick={() => setConfirmDel(c)}
							className="text-xs text-gray-400 hover:text-red-500 transition-colors"
						>
							删除
						</button>
					)}
				</div>
				<p
					className={`text-sm mt-1 break-words ${
						c.is_deleted
							? "text-gray-400 dark:text-gray-600 italic"
							: "text-gray-700 dark:text-gray-300"
					}`}
				>
					{c.is_deleted ? "评论已删除" : c.content}
				</p>
				{!c.is_deleted && (
					<button
						type="button"
						onClick={() => {
							if (!user)
								return router.push(
									`/login?returnTo=${encodeURIComponent(`/video/${videoId}`)}`,
								);
							setReplyTo(c);
						}}
						className="text-xs text-gray-400 hover:text-primary-600 mt-1 transition-colors"
					>
						回复
					</button>
				)}
			</div>
		</div>
	);

	return (
		<div className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm mt-4 p-6">
			<h2 className="text-lg font-bold text-gray-900 dark:text-gray-100 mb-1">
				评论{" "}
				<span className="text-sm font-normal text-gray-400">({total})</span>
			</h2>

			<div className="flex gap-3 mt-4">
				<div className="w-8 h-8 bg-primary-100 dark:bg-primary-900/30 rounded-full flex items-center justify-center shrink-0">
					<span className="text-sm font-semibold text-primary-700 dark:text-primary-400">
						{(user?.username || "U").charAt(0).toUpperCase()}
					</span>
				</div>
				<div className="flex-1">
					{replyTo && (
						<div className="flex items-center gap-2 text-xs text-gray-500 dark:text-gray-400 mb-2">
							<span>
								回复 @{replyTo.author}：{replyTo.content.slice(0, 30)}
								{replyTo.content.length > 30 ? "…" : ""}
							</span>
							<button
								type="button"
								onClick={() => setReplyTo(null)}
								className="text-gray-400 hover:text-red-500"
							>
								取消
							</button>
						</div>
					)}
					<textarea
						ref={textareaRef}
						rows={2}
						value={content}
						onChange={(e) => setContent(e.target.value)}
						placeholder={user ? "友善发言，文明评论" : "登录后参与评论"}
						disabled={!user}
						className="w-full px-3 py-2 border-b border-gray-200 dark:border-gray-700 focus:border-primary-500 dark:bg-transparent dark:text-gray-100 focus:outline-none text-sm resize-none"
					/>
					{error && <p className="text-xs text-red-500 mt-1">{error}</p>}
					<div className="flex justify-end mt-2">
						{user ? (
							<button
								type="button"
								onClick={submit}
								disabled={submitting || !content.trim()}
								className="px-4 py-1.5 bg-primary-600 text-white text-sm rounded-full hover:bg-primary-700 disabled:opacity-50 disabled:cursor-not-allowed"
							>
								{submitting ? "发表中..." : replyTo ? "回复" : "发表评论"}
							</button>
						) : (
							<button
								type="button"
								onClick={() =>
									router.push(
										`/login?returnTo=${encodeURIComponent(`/video/${videoId}`)}`,
									)
								}
								className="px-4 py-1.5 bg-primary-600 text-white text-sm rounded-full hover:bg-primary-700"
							>
								登录
							</button>
						)}
					</div>
				</div>
			</div>

			{loading ? (
				<div className="flex justify-center py-8">
					<div className="animate-spin rounded-full h-6 w-6 border-b-2 border-primary-600" />
				</div>
			) : loadError ? (
				<div className="text-center py-8">
					<p className="text-sm text-gray-400 dark:text-gray-500 mb-2">
						评论加载失败
					</p>
					<button
						onClick={load}
						className="text-sm text-primary-600 dark:text-primary-400 hover:underline"
					>
						重试
					</button>
				</div>
			) : topLevel.length === 0 ? (
				<p className="text-center text-sm text-gray-400 dark:text-gray-500 py-8">
					还没有评论，来抢沙发吧
				</p>
			) : (
				<div className="mt-2">
					{topLevel.map((c) => (
						<div key={c.id}>
							{renderComment(c, false)}
							{repliesOf(c.id).map((r) => renderComment(r, true))}
						</div>
					))}
					{hasMore && (
						<div className="text-center mt-4">
							<button
								type="button"
								onClick={loadMore}
								disabled={loadingMore}
								className="px-4 py-1.5 text-sm text-primary-600 dark:text-primary-400 border border-primary-300 dark:border-primary-700 rounded-full hover:bg-primary-50 dark:hover:bg-primary-900/20 transition-colors disabled:opacity-50"
							>
								{loadingMore
									? "加载中..."
									: `加载更多评论（还有 ${total - comments.length} 条）`}
							</button>
						</div>
					)}
				</div>
			)}

			<ConfirmDialog
				isOpen={!!confirmDel}
				onClose={() => setConfirmDel(null)}
				onConfirm={remove}
				title="删除评论"
				message="确定要删除这条评论吗？此操作不可撤销。"
				confirmText="删除"
				cancelText="取消"
				type="danger"
			/>
		</div>
	);
}
