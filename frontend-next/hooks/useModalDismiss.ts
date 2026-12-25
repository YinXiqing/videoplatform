"use client";
import { useEffect } from "react";

/**
 * 通用弹窗行为：ESC 关闭 + body 滚动锁定。
 * 用于裸 div 弹窗（无 radix 包装的场景）。返回遮罩 onClick 处理器。
 */
export function useModalDismiss(onClose: () => void, enabled = true) {
	useEffect(() => {
		if (!enabled) return;
		const onKey = (e: KeyboardEvent) => {
			if (e.key === "Escape") onClose();
		};
		document.addEventListener("keydown", onKey);
		const prev = document.body.style.overflow;
		document.body.style.overflow = "hidden";
		return () => {
			document.removeEventListener("keydown", onKey);
			document.body.style.overflow = prev;
		};
	}, [onClose, enabled]);

	return {
		onBackdropClick: (e: React.MouseEvent) => {
			if (e.target === e.currentTarget) onClose();
		},
	};
}
