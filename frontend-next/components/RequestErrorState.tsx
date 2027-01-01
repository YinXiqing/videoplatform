import { CircleAlert } from "lucide-react";

interface RequestErrorStateProps {
	title: string;
	description: string;
	onRetry: () => void;
	retryLabel?: string;
}

export default function RequestErrorState({
	title,
	description,
	onRetry,
	retryLabel = "重试",
}: RequestErrorStateProps) {
	return (
		<div
			role="alert"
			className="rounded-2xl border border-red-200 bg-white px-6 py-12 text-center dark:border-red-900/50 dark:bg-[#1a1a1a]"
		>
			<div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-red-50 text-red-500 dark:bg-red-900/20 dark:text-red-400">
				<CircleAlert className="h-6 w-6" aria-hidden="true" />
			</div>
			<h2 className="text-lg font-semibold text-gray-900 dark:text-gray-100">
				{title}
			</h2>
			<p className="mt-2 text-sm text-gray-500 dark:text-gray-400">
				{description}
			</p>
			<button
				type="button"
				onClick={onRetry}
				className="mt-6 inline-flex min-h-10 items-center rounded-lg bg-primary-600 px-4 py-2 text-sm font-medium text-white hover:bg-primary-700"
			>
				{retryLabel}
			</button>
		</div>
	);
}
