import type { LucideIcon } from "lucide-react";
import { Video as VideoIcon } from "lucide-react";
import type { ReactNode } from "react";

interface EmptyStateProps {
	title: string;
	description: string;
	icon?: LucideIcon;
	children?: ReactNode;
}

export default function EmptyState({
	title,
	description,
	icon: Icon = VideoIcon,
	children,
}: EmptyStateProps) {
	return (
		<div className="rounded-2xl border border-dashed border-gray-300 bg-white px-6 py-12 text-center dark:border-gray-700 dark:bg-[#1a1a1a]">
			<div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-gray-100 text-gray-400 dark:bg-[#2a2a2a] dark:text-gray-500">
				<Icon className="h-6 w-6" aria-hidden="true" />
			</div>
			<h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100">
				{title}
			</h2>
			<p className="mt-2 text-sm text-gray-500 dark:text-gray-400">
				{description}
			</p>
			{children && (
				<div className="mt-6 flex flex-wrap justify-center gap-3">
					{children}
				</div>
			)}
		</div>
	);
}
