import { VideoGridSkeleton } from "@/components/VideoSkeletons";

export default function SearchLoading() {
	return (
		<div className="min-h-screen bg-gray-50 py-6 dark:bg-[#0f0f0f] sm:py-8">
			<div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 2xl:max-w-[96rem]">
				<div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
					<div className="space-y-2 animate-pulse">
						<div className="h-8 w-64 rounded bg-gray-200 dark:bg-[#333]" />
						<div className="h-4 w-24 rounded bg-gray-200 dark:bg-[#333]" />
					</div>
					<div className="h-10 w-36 animate-pulse rounded-lg bg-gray-200 dark:bg-[#333]" />
				</div>
				<div
					aria-hidden="true"
					className="mb-5 flex animate-pulse flex-col gap-3 rounded-xl border border-gray-200 bg-white p-3 dark:border-gray-800 dark:bg-[#1f1f1f] sm:p-4 lg:flex-row lg:items-center lg:justify-between"
				>
					<div className="flex items-center gap-2">
						<div className="h-4 w-8 rounded bg-gray-200 dark:bg-[#333]" />
						<div className="h-9 w-14 rounded-full bg-gray-200 dark:bg-[#333]" />
						<div className="h-9 w-14 rounded-full bg-gray-200 dark:bg-[#333]" />
					</div>
					<div className="flex items-center gap-2">
						<div className="h-4 w-8 shrink-0 rounded bg-gray-200 dark:bg-[#333]" />
						<div className="h-9 w-16 rounded-full bg-gray-200 dark:bg-[#333]" />
						<div className="h-9 w-20 rounded-full bg-gray-200 dark:bg-[#333]" />
						<div className="h-9 w-16 rounded-full bg-gray-200 dark:bg-[#333]" />
					</div>
				</div>
				<VideoGridSkeleton columns="adaptive" />
			</div>
		</div>
	);
}
