"use client";
import { useCallback, useEffect, useState } from "react";

const styles: Record<string, { bar: string; icon: string; path: string }> = {
	success: {
		bar: "bg-white dark:bg-[#2a2a2a] border border-gray-200 dark:border-gray-700 text-gray-800 dark:text-gray-200",
		icon: "text-green-500",
		path: "M5 13l4 4L19 7",
	},
	error: {
		bar: "bg-white dark:bg-[#2a2a2a] border border-gray-200 dark:border-gray-700 text-gray-800 dark:text-gray-200",
		icon: "text-red-500",
		path: "M6 18L18 6M6 6l12 12",
	},
	warning: {
		bar: "bg-white dark:bg-[#2a2a2a] border border-gray-200 dark:border-gray-700 text-gray-800 dark:text-gray-200",
		icon: "text-yellow-500",
		path: "M12 9v4m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z",
	},
	info: {
		bar: "bg-white dark:bg-[#2a2a2a] border border-gray-200 dark:border-gray-700 text-gray-800 dark:text-gray-200",
		icon: "text-blue-500",
		path: "M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z",
	},
};

export default function Toast({
	message,
	type = "success",
	onClose,
	action,
}: {
	message: string;
	type?: "success" | "error" | "warning" | "info";
	onClose: () => void;
	action?: { label: string; onClick: () => void };
}) {
	const [visible, setVisible] = useState(false);
	const [paused, setPaused] = useState(false);
	const s = styles[type];

	const close = useCallback(() => {
		setVisible(false);
		setTimeout(onClose, 300);
	}, [onClose]);

	useEffect(() => {
		requestAnimationFrame(() => setVisible(true));
		if (paused) return; // hover 暂停自动消失
		const t = setTimeout(close, 4000);
		return () => clearTimeout(t);
	}, [paused, close]);

	return (
		<div
			role="status"
			aria-live="polite"
			className={`fixed top-6 left-1/2 z-[100] -translate-x-1/2 transition-all duration-300 ${visible ? "opacity-100 translate-y-0" : "opacity-0 -translate-y-3"}`}
		>
			<div
				onMouseEnter={() => setPaused(true)}
				onMouseLeave={() => setPaused(false)}
				className={`${s.bar} flex items-center gap-3 px-5 py-3 rounded-xl shadow-lg text-sm font-medium min-w-[260px] max-w-[480px]`}
			>
				<svg
					className={`w-5 h-5 flex-shrink-0 ${s.icon}`}
					fill="none"
					stroke="currentColor"
					strokeWidth={2}
					viewBox="0 0 24 24"
				>
					<path strokeLinecap="round" strokeLinejoin="round" d={s.path} />
				</svg>
				<span className="flex-1">{message}</span>
				{action && (
					<button
						onClick={() => {
							action.onClick();
							close();
						}}
						className="text-primary-600 dark:text-primary-400 hover:underline font-medium flex-shrink-0"
					>
						{action.label}
					</button>
				)}
				<button
					onClick={close}
					className="text-gray-400 hover:text-gray-600 dark:hover:text-gray-300 flex-shrink-0"
					aria-label="关闭"
				>
					<svg
						className="w-4 h-4"
						fill="none"
						stroke="currentColor"
						strokeWidth={2}
						viewBox="0 0 24 24"
					>
						<path
							strokeLinecap="round"
							strokeLinejoin="round"
							d="M6 18L18 6M6 6l12 12"
						/>
					</svg>
				</button>
			</div>
		</div>
	);
}
