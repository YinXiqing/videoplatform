import { VideoGridSkeleton } from "@/components/VideoSkeletons";

export default function CategoryLoading() {
	return (
		<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f]">
			<div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8 lg:px-8 2xl:max-w-[96rem]">
				<div className="mb-5 rounded-xl border border-gray-200 bg-white p-4 shadow-sm dark:border-gray-800 dark:bg-[#1f1f1f] sm:p-5">
					<div className="mb-4 flex items-start justify-between gap-4">
						<div className="min-w-0 flex-1">
							<div className="mb-2 h-4 w-16 animate-pulse rounded bg-gray-200 dark:bg-[#2a2a2a]" />
							<div className="mb-2 h-8 w-48 max-w-full animate-pulse rounded bg-gray-200 dark:bg-[#2a2a2a]" />
							<div className="h-4 w-72 max-w-full animate-pulse rounded bg-gray-200 dark:bg-[#2a2a2a]" />
						</div>
						<div className="hidden h-9 w-24 animate-pulse rounded-lg bg-gray-200 dark:bg-[#2a2a2a] sm:block" />
					</div>
					<div className="mb-3 flex gap-2">
						<div className="h-9 w-16 animate-pulse rounded-full bg-gray-200 dark:bg-[#2a2a2a]" />
						<div className="h-9 w-16 animate-pulse rounded-full bg-gray-200 dark:bg-[#2a2a2a]" />
					</div>
					<div className="flex gap-2 overflow-hidden">
						<div className="h-9 w-16 shrink-0 animate-pulse rounded-full bg-gray-200 dark:bg-[#2a2a2a]" />
						<div className="h-9 w-20 shrink-0 animate-pulse rounded-full bg-gray-200 dark:bg-[#2a2a2a]" />
						<div className="h-9 w-24 shrink-0 animate-pulse rounded-full bg-gray-200 dark:bg-[#2a2a2a]" />
					</div>
				</div>
				<VideoGridSkeleton columns="adaptive" />
			</div>
		</div>
	);
}
