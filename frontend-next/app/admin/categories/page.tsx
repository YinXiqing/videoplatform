"use client";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { RequireAdmin } from "@/components/AuthGuard";
import ConfirmDialog from "@/components/ConfirmDialog";
import Toast from "@/components/Toast";
import api from "@/lib/api";
import type { Category } from "@/types";

export default function AdminCategories() {
	const [categories, setCategories] = useState<Category[]>([]);
	const [loading, setLoading] = useState(true);
	const [showForm, setShowForm] = useState(false);
	const [editing, setEditing] = useState<Category | null>(null);
	const [form, setForm] = useState({ name: "", slug: "", description: "" });
	const [toast, setToast] = useState<{
		msg: string;
		type: "success" | "error";
	} | null>(null);
	const [submitting, setSubmitting] = useState(false);
	const [confirm, setConfirm] = useState<{
		isOpen: boolean;
		target?: Category;
	}>({ isOpen: false });

	const load = useCallback(async () => {
		setLoading(true);
		try {
			const res = await api.get("/video/categories");
			setCategories(res.data.categories || []);
		} catch {
			setToast({ msg: "加载失败", type: "error" });
		} finally {
			setLoading(false);
		}
	}, []);

	useEffect(() => {
		load();
	}, [load]);

	const openCreate = () => {
		setEditing(null);
		setForm({ name: "", slug: "", description: "" });
		setShowForm(true);
	};

	const openEdit = (c: Category) => {
		setEditing(c);
		setForm({ name: c.name, slug: c.slug, description: c.description || "" });
		setShowForm(true);
	};

	const submit = async () => {
		if (!form.name.trim())
			return setToast({ msg: "请输入分类名", type: "error" });
		setSubmitting(true);
		try {
			if (editing) {
				await api.put(`/admin/categories/${editing.id}`, {
					name: form.name,
					slug: form.slug || undefined,
					description: form.description,
				});
				setToast({ msg: "分类已更新", type: "success" });
			} else {
				await api.post("/admin/categories", form);
				setToast({ msg: "分类已创建", type: "success" });
			}
			setShowForm(false);
			await load();
		} catch (e: any) {
			setToast({ msg: e.response?.data?.detail || "操作失败", type: "error" });
		} finally {
			setSubmitting(false);
		}
	};

	const remove = async () => {
		if (!confirm.target) return;
		try {
			await api.delete(`/admin/categories/${confirm.target.id}`);
			setToast({ msg: "分类已删除", type: "success" });
			await load();
		} catch (e: any) {
			setToast({ msg: e.response?.data?.detail || "删除失败", type: "error" });
		} finally {
			setConfirm({ isOpen: false });
		}
	};

	return (
		<RequireAdmin>
			<div className="p-4 sm:p-6 max-w-3xl mx-auto">
				<div className="flex items-center justify-between mb-4">
					<h1 className="text-xl font-bold text-gray-900 dark:text-gray-100">
						分类管理
					</h1>
					<button
						type="button"
						onClick={openCreate}
						className="flex items-center gap-1.5 px-3 py-2 bg-primary-600 text-white text-sm rounded-lg hover:bg-primary-700"
					>
						<Plus className="w-4 h-4" />
						新建分类
					</button>
				</div>

				{showForm && (
					<div className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm p-4 mb-4">
						<div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
							<div>
								<label className="block text-xs text-gray-500 dark:text-gray-400 mb-1">
									名称 *
								</label>
								<input
									value={form.name}
									onChange={(e) => setForm({ ...form, name: e.target.value })}
									placeholder="如：搞笑"
									className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100"
								/>
							</div>
							<div>
								<label className="block text-xs text-gray-500 dark:text-gray-400 mb-1">
									slug（URL 标识，可留空自动生成）
								</label>
								<input
									value={form.slug}
									onChange={(e) => setForm({ ...form, slug: e.target.value })}
									placeholder="如：funny"
									className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100"
								/>
							</div>
							<div className="sm:col-span-2">
								<label className="block text-xs text-gray-500 dark:text-gray-400 mb-1">
									描述
								</label>
								<input
									value={form.description}
									onChange={(e) =>
										setForm({ ...form, description: e.target.value })
									}
									className="w-full px-3 py-2 border border-gray-300 dark:border-gray-600 rounded-lg text-sm focus:outline-none focus:ring-2 focus:ring-primary-500 dark:bg-[#2a2a2a] dark:text-gray-100"
								/>
							</div>
						</div>
						<div className="flex justify-end gap-2 mt-3">
							<button
								type="button"
								onClick={() => setShowForm(false)}
								className="px-4 py-1.5 text-sm text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-800 rounded-lg"
							>
								取消
							</button>
							<button
								type="button"
								onClick={submit}
								disabled={submitting}
								className="px-4 py-1.5 text-sm bg-primary-600 text-white rounded-lg hover:bg-primary-700 disabled:opacity-50"
							>
								{submitting ? "处理中..." : editing ? "保存" : "创建"}
							</button>
						</div>
					</div>
				)}

				{loading ? (
					<div className="flex justify-center py-16">
						<div className="animate-spin rounded-full h-6 w-6 border-b-2 border-primary-600" />
					</div>
				) : (
					<div className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm divide-y divide-gray-100 dark:divide-gray-800">
						{categories.map((c) => (
							<div key={c.id} className="flex items-center gap-3 px-4 py-3">
								<span className="w-8 h-8 rounded-md bg-gray-100 dark:bg-gray-800 flex items-center justify-center text-xs font-bold text-gray-500 dark:text-gray-400 shrink-0">
									{c.name.charAt(0)}
								</span>
								<div className="flex-1 min-w-0">
									<p className="font-medium text-sm text-gray-900 dark:text-gray-100">
										{c.name}
										<span className="ml-2 text-xs text-gray-400">
											/{c.slug}
										</span>
									</p>
									<p className="text-xs text-gray-400 dark:text-gray-500 truncate">
										{c.description || "无描述"} · {c.video_count ?? 0} 个视频
									</p>
								</div>
								<button
									type="button"
									onClick={() => openEdit(c)}
									className="p-2 text-gray-400 hover:text-primary-600 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800"
								>
									<Pencil className="w-4 h-4" />
								</button>
								<button
									type="button"
									onClick={() => setConfirm({ isOpen: true, target: c })}
									className="p-2 text-gray-400 hover:text-red-500 rounded-lg hover:bg-gray-100 dark:hover:bg-gray-800"
								>
									<Trash2 className="w-4 h-4" />
								</button>
							</div>
						))}
						{categories.length === 0 && (
							<p className="text-center py-10 text-sm text-gray-400">
								暂无分类
							</p>
						)}
					</div>
				)}

				<ConfirmDialog
					isOpen={confirm.isOpen}
					onClose={() => setConfirm({ isOpen: false })}
					onConfirm={remove}
					title="删除分类"
					message={`确定删除「${confirm.target?.name}」吗？该分类下的视频将变为未分类。`}
					type="danger"
					confirmText="删除"
					cancelText="取消"
				/>
				{toast && (
					<Toast
						message={toast.msg}
						type={toast.type}
						onClose={() => setToast(null)}
					/>
				)}
			</div>
		</RequireAdmin>
	);
}
