export default function CategoriesLoading() {
	return (
		<div className="min-h-screen bg-gray-50 dark:bg-[#0f0f0f]">
			<div className="mx-auto max-w-7xl px-4 py-6 sm:px-6 sm:py-8 lg:px-8 2xl:max-w-[96rem]">
				<header className="mb-6">
					<div className="mb-2 h-4 w-20 animate-pulse rounded bg-gray-200 dark:bg-[#2a2a2a]" />
					<div className="mb-2 h-8 w-36 animate-pulse rounded bg-gray-200 dark:bg-[#2a2a2a]" />
					<div className="h-4 w-72 max-w-full animate-pulse rounded bg-gray-200 dark:bg-[#2a2a2a]" />
				</header>
				<div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
					<div className="h-11 w-full animate-pulse rounded-xl bg-gray-200 dark:bg-[#2a2a2a] sm:max-w-sm" />
					<div className="h-4 w-20 animate-pulse rounded bg-gray-200 dark:bg-[#2a2a2a]" />
				</div>
				<div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,16rem),1fr))] gap-4 xl:gap-5 2xl:gap-6">
					{Array.from({ length: 8 }, (_, index) => (
						<div
							key={index}
							className="min-h-48 animate-pulse rounded-xl border border-gray-200 bg-white p-5 dark:border-gray-800 dark:bg-[#1f1f1f]"
						>
							<div className="mb-4 flex items-center justify-between">
								<div className="h-11 w-11 rounded-xl bg-gray-200 dark:bg-[#2a2a2a]" />
								<div className="h-7 w-20 rounded-full bg-gray-200 dark:bg-[#2a2a2a]" />
							</div>
							<div className="mb-2 h-5 w-28 rounded bg-gray-200 dark:bg-[#2a2a2a]" />
							<div className="mb-1 h-4 w-full rounded bg-gray-200 dark:bg-[#2a2a2a]" />
							<div className="h-4 w-3/4 rounded bg-gray-200 dark:bg-[#2a2a2a]" />
						</div>
					))}
				</div>
			</div>
		</div>
	);
}
