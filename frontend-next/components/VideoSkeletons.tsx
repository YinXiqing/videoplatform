import {
	VIDEO_GRID_COLUMNS,
	VIDEO_GRID_GAPS,
	WIDE_VIDEO_GRID_COLUMNS,
} from "@/components/video-grid-layout";

interface VideoGridSkeletonProps {
	count?: number;
	columns?: "three" | "four" | "adaptive" | "wide";
}

export function VideoGridSkeleton({
	count = 8,
	columns = "four",
}: VideoGridSkeletonProps) {
	const columnClass =
		columns === "three"
			? "grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3"
			: columns === "adaptive"
				? `${VIDEO_GRID_COLUMNS} ${VIDEO_GRID_GAPS}`
				: columns === "wide"
					? `${WIDE_VIDEO_GRID_COLUMNS} ${VIDEO_GRID_GAPS}`
					: "grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4";

	return (
		<div role="status" aria-label="正在加载视频">
			<span className="sr-only">正在加载视频</span>
			<div aria-hidden="true" className={`grid ${columnClass}`}>
				{Array.from({ length: count }, (_, index) => (
					<div
						key={index}
						className="overflow-hidden rounded-xl bg-white shadow-sm animate-pulse dark:bg-[#1f1f1f]"
					>
						<div className="aspect-video bg-gray-200 dark:bg-[#2a2a2a]" />
						<div className="px-3 py-2">
							<div className="mb-1 h-9 w-3/4 rounded bg-gray-200 dark:bg-[#333]" />
							<div className="h-3 w-1/2 rounded bg-gray-200 dark:bg-[#333]" />
						</div>
					</div>
				))}
			</div>
		</div>
	);
}

interface VideoRowsSkeletonProps {
	count?: number;
	variant?: "card" | "management" | "related";
}

export function VideoRowsSkeleton({
	count = 5,
	variant = "card",
}: VideoRowsSkeletonProps) {
	const management = variant === "management";
	const related = variant === "related";

	return (
		<div
			role="status"
			aria-label="正在加载视频"
			className={
				management ? "space-y-4 p-8" : related ? "space-y-3" : "space-y-4"
			}
		>
			<span className="sr-only">正在加载视频</span>
			<div aria-hidden="true" className="space-y-4">
				{Array.from({ length: count }, (_, index) => (
					<div
						key={index}
						className={
							related
								? "flex animate-pulse gap-3"
								: management
									? "flex animate-pulse items-center gap-4"
									: "flex animate-pulse gap-4 rounded-xl bg-white p-4 dark:bg-[#1f1f1f]"
						}
					>
						<div
							className={`shrink-0 rounded-lg bg-gray-200 dark:bg-[#333] ${
								related
									? "h-20 w-32"
									: management
										? "h-[4.5rem] w-28 sm:h-20 sm:w-32"
										: "h-24 w-40"
							}`}
						/>
						<div className="flex-1 space-y-2 py-1">
							<div
								className={`rounded bg-gray-200 dark:bg-[#333] ${
									related
										? "h-3.5 w-3/4"
										: management
											? "h-4 w-1/3"
											: "h-4 w-3/4"
								}`}
							/>
							<div
								className={`h-3 rounded bg-gray-200 dark:bg-[#333] ${
									management ? "w-1/4" : "w-1/3"
								}`}
							/>
							{related && (
								<div className="h-3 w-1/2 rounded bg-gray-200 dark:bg-[#333]" />
							)}
						</div>
						{management && (
							<div className="hidden h-6 w-16 shrink-0 rounded-full bg-gray-200 dark:bg-[#333] sm:block" />
						)}
					</div>
				))}
			</div>
		</div>
	);
}
