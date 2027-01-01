import "./globals.css";
import { type ReactNode, Suspense } from "react";
import AgeGate from "@/components/AgeGate";
import MobileNavSpacer from "@/components/MobileNavSpacer";
import Navbar from "@/components/Navbar";
import Sidebar from "@/components/Sidebar";
import TagBar from "@/components/TagBar";
import { AuthProvider } from "@/contexts/AuthContext";
import { SidebarProvider } from "@/contexts/SidebarContext";
import { QueryProvider } from "@/lib/query";

export const viewport = { themeColor: "#e11d48" };

export const metadata = {
	metadataBase: new URL(
		process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:3000",
	),
	title: {
		default: "视频平台 - 分享你的精彩瞬间",
		template: "%s",
	},
	description: "轻量级视频分享平台，上传、分享、发现有趣的视频内容",
	manifest: "/manifest.json",
	icons: { icon: "/favicon.svg?v=3", apple: "/icon-192.svg?v=3" },
	openGraph: {
		type: "website",
		locale: "zh_CN",
		siteName: "视频平台",
		title: "视频平台 - 分享你的精彩瞬间",
		description: "轻量级视频分享平台，上传、分享、发现有趣的视频内容",
	},
	twitter: {
		card: "summary_large_image",
		title: "视频平台",
		description: "轻量级视频分享平台",
	},
	robots: {
		index: true,
		follow: true,
	},
};

export default function RootLayout({ children }: { children: ReactNode }) {
	return (
		<html lang="zh-CN" suppressHydrationWarning>
			<body>
				<script
					dangerouslySetInnerHTML={{
						__html: `
	          history.scrollRestoration='manual';
	          (function(){
	            var t = localStorage.getItem('theme');
	            if (t === 'light') { document.documentElement.classList.remove('dark'); return; }
	            if (t === 'dark') { document.documentElement.classList.add('dark'); return; }
	            if (window.matchMedia('(prefers-color-scheme: dark)').matches) document.documentElement.classList.add('dark');
	            else document.documentElement.classList.remove('dark');
	          })();
	        `,
					}}
				/>
				<QueryProvider>
					<AuthProvider>
						<SidebarProvider>
							<AgeGate />
							<Suspense fallback={null}>
								<Navbar />
							</Suspense>
							<div className="flex">
								<Sidebar />
								<div className="flex-1 min-w-0">
									<Suspense fallback={null}>
										<TagBar />
									</Suspense>
									<main className="flex-1">{children}</main>
									<MobileNavSpacer />
								</div>
							</div>
						</SidebarProvider>
					</AuthProvider>
				</QueryProvider>
			</body>
		</html>
	);
}
