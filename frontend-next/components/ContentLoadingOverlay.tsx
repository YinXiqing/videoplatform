import { LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";

export function LoadingStatus({
	label,
	className = "",
}: {
	label: string;
	className?: string;
}) {
	return (
		<div
			role="status"
			aria-label={label}
			className={`flex items-center gap-2 text-sm ${className}`}
		>
			<LoaderCircle
				className="h-4 w-4 animate-spin text-primary-600"
				aria-hidden="true"
			/>
			{label}
		</div>
	);
}

interface ContentLoadingOverlayProps {
	active: boolean;
	label: string;
	children: ReactNode;
}

export default function ContentLoadingOverlay({
	active,
	label,
	children,
}: ContentLoadingOverlayProps) {
	if (!active) return children;

	return (
		<div className="relative" aria-busy="true">
			<div aria-hidden="true" className="pointer-events-none opacity-50">
				{children}
			</div>
			<div className="absolute inset-0 z-10 flex justify-center bg-white/70 pt-8 backdrop-blur-[1px] dark:bg-[#0f0f0f]/60">
				<LoadingStatus
					label={label}
					className="h-fit rounded-full bg-white px-4 py-2 font-medium text-gray-700 shadow-md dark:bg-[#1f1f1f] dark:text-gray-200"
				/>
			</div>
		</div>
	);
}
