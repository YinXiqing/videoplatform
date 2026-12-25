"use client";
import { useEffect, useRef, useState } from "react";
import { useModalDismiss } from "@/hooks/useModalDismiss";

const typeStyles: Record<string, { btn: string; icon: string }> = {
	success: { btn: "bg-green-600 hover:bg-green-700", icon: "text-green-600" },
	danger: { btn: "bg-red-600 hover:bg-red-700", icon: "text-red-600" },
	warning: {
		btn: "bg-yellow-600 hover:bg-yellow-700",
		icon: "text-yellow-600",
	},
	info: { btn: "bg-blue-600 hover:bg-blue-700", icon: "text-blue-600" },
};

interface ConfirmDialogProps {
	isOpen: boolean;
	onClose: () => void;
	onConfirm?: () => void | Promise<void>;
	title?: string;
	message?: string;
	confirmText?: string;
	cancelText?: string;
	type?: string;
}

export default function ConfirmDialog({
	isOpen,
	onClose,
	onConfirm,
	title = "确认操作",
	message = "确定要执行此操作吗？",
	confirmText = "确认",
	cancelText = "取消",
	type = "danger",
}: ConfirmDialogProps) {
	const [pending, setPending] = useState(false);
	const cancelRef = useRef<HTMLButtonElement>(null);
	const { onBackdropClick } = useModalDismiss(onClose, isOpen);

	// 打开时聚焦取消按钮（安全默认）；关闭时复位 pending
	useEffect(() => {
		if (isOpen) cancelRef.current?.focus();
		else setPending(false);
	}, [isOpen]);

	if (!isOpen) return null;
	const s = typeStyles[type] ?? typeStyles.danger;

	const handleConfirm = () => {
		if (!onConfirm || pending) return;
		setPending(true);
		Promise.resolve(onConfirm()).finally(() => setPending(false));
	};

	return (
		<div
			className="fixed inset-0 bg-black/50 flex items-center justify-center z-[90]"
			onClick={onBackdropClick}
		>
			<div
				role="dialog"
				aria-modal="true"
				aria-label={title}
				className="bg-white dark:bg-[#1f1f1f] rounded-xl shadow-2xl p-6 max-w-md w-full mx-4"
			>
				<h3
					className={`text-lg font-semibold text-gray-900 dark:text-gray-100 mb-2 ${s.icon}`}
				>
					{title}
				</h3>
				<p className="text-gray-600 dark:text-gray-400 mb-6">{message}</p>
				<div className="flex space-x-3 justify-end">
					<button
						ref={cancelRef}
						onClick={onClose}
						disabled={pending}
						className="px-4 py-2 text-gray-700 dark:text-gray-300 bg-gray-100 dark:bg-[#2a2a2a] hover:bg-gray-200 dark:hover:bg-[#333] rounded-lg transition-colors disabled:opacity-50"
					>
						{cancelText}
					</button>
					<button
						onClick={handleConfirm}
						disabled={pending}
						className={`px-4 py-2 text-white rounded-lg transition-colors disabled:opacity-50 ${s.btn}`}
					>
						{pending ? "处理中..." : confirmText}
					</button>
				</div>
			</div>
		</div>
	);
}
