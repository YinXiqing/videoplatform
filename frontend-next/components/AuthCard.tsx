import type { ReactNode } from "react";
import { Card } from "@/components/ui/card";

interface AuthCardProps {
	icon: ReactNode;
	title: string;
	description?: ReactNode;
	children: ReactNode;
}

export default function AuthCard({
	icon,
	title,
	description,
	children,
}: AuthCardProps) {
	return (
		<Card
			role="region"
			aria-labelledby="auth-card-title"
			className="w-full max-w-md rounded-2xl border border-gray-200 p-6 shadow-sm dark:border-gray-800 sm:p-8"
		>
			<div className="mb-6 text-center sm:mb-8">
				<div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-primary-600">
					{icon}
				</div>
				<h1
					id="auth-card-title"
					className="text-2xl font-extrabold text-gray-900 dark:text-gray-100"
				>
					{title}
				</h1>
				{description && (
					<p className="mt-2 text-sm text-gray-600 dark:text-gray-400">
						{description}
					</p>
				)}
			</div>
			{children}
		</Card>
	);
}
