"use client";
import { usePathname } from "next/navigation";
import { hasMobileNavigation } from "@/lib/navigation";

export default function MobileNavSpacer() {
	const pathname = usePathname();
	if (!hasMobileNavigation(pathname)) return null;
	return (
		<div
			id="mobile-nav-spacer"
			className="h-[calc(4rem+env(safe-area-inset-bottom))] md:hidden"
		/>
	);
}
