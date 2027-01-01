"use client";
import Image from "next/image";
import Link from "next/link";
import { memo, useEffect, useRef, useState } from "react";
import { loadHls } from "@/lib/hls";
import type { Video } from "@/types";

function VideoCard({
	video,
	formatViews,
	formatDuration,
	priority = false,
}: {
	video: Video;
	formatViews?: (v: number) => string;
	formatDuration?: (s: number) => string;
	priority?: boolean;
}) {
	const [imgError, setImgError] = useState(false);
	const [isHovered, setIsHovered] = useState(false);
	const [videoLoaded, setVideoLoaded] = useState(false);
	const [hlsError, setHlsError] = useState(false);
	const [inViewport, setInViewport] = useState(false);
	const [progress, setProgress] = useState(0);
	const cardRef = useRef<HTMLDivElement>(null);
	const videoRef = useRef<HTMLVideoElement>(null);
	const hlsRef = useRef<any>(null);
	const loadedRef = useRef(false);
	const isHoveredRef = useRef(false);

	// IntersectionObserver: 卡片进入/离开视口（提前 150px 触发）
	useEffect(() => {
		const el = cardRef.current;
		if (!el) return;
		const obs = new IntersectionObserver(
			([e]) => setInViewport(e.isIntersecting),
			{ rootMargin: "150px" },
		);
		obs.observe(el);
		return () => obs.disconnect();
	}, []);

	// 进入视口后预加载 HLS（惰性加载 hls.js 并挂到 window.Hls），解码一帧后暂停
	useEffect(() => {
		if (!inViewport || hlsError || !video.hls_ready) return;
		const el = videoRef.current;
		if (!el) return;
		if (loadedRef.current) {
			// 已预载过：回屏恢复加载；仍处悬停态则继续播放
			if (hlsRef.current) hlsRef.current.startLoad();
			if (isHoveredRef.current) el.play().catch(() => {});
			return;
		}

		const src = `/api/video/hls/${video.id}/index.m3u8`;
		let cancelled = false;
		let eventCleanup: (() => void) | null = null;

		const startNative = () => {
			el.src = src;
			const onLoaded = () => {
				el.pause();
				el.currentTime = 0;
				loadedRef.current = true;
				setVideoLoaded(true);
				if (isHoveredRef.current) el.play().catch(() => {});
			};
			el.addEventListener("loadeddata", onLoaded);
			eventCleanup = () => el.removeEventListener("loadeddata", onLoaded);
		};

		loadHls().then((Hls) => {
			if (cancelled || !el) return;

			if (Hls?.isSupported()) {
				const hls = new Hls({
					enableWorker: true,
					maxBufferLength: 2,
					startLevel: 0,
				});
				hlsRef.current = hls;
				hls.loadSource(src);
				hls.attachMedia(el);

				let preloaded = false;
				hls.on(Hls.Events.MANIFEST_PARSED, () => {
					el.play().catch(() => {});
				});
				hls.on(Hls.Events.ERROR, (_e: any, data: any) => {
					if (data.fatal) {
						setHlsError(true);
						hls.destroy();
						if (hlsRef.current === hls) hlsRef.current = null;
					}
				});

				const onPlaying = () => {
					if (preloaded) return;
					preloaded = true;
					el.pause();
					el.currentTime = 0;
					loadedRef.current = true;
					setVideoLoaded(true);
					if (isHoveredRef.current) el.play().catch(() => {});
				};
				el.addEventListener("playing", onPlaying);
				eventCleanup = () => el.removeEventListener("playing", onPlaying);
			} else if (el.canPlayType("application/vnd.apple.mpegurl")) {
				startNative();
			}
		});

		return () => {
			cancelled = true;
			eventCleanup?.();
			el.pause();
			if (loadedRef.current) {
				// 已完成预载：保留实例，离屏只停止加载，回屏复用（避免重复下载 m3u8+分片）
				if (hlsRef.current) hlsRef.current.stopLoad();
			} else {
				// 预载未完成就离屏（快速滚过的罕见场景）：销毁，回屏重新加载
				if (hlsRef.current) {
					hlsRef.current.destroy();
					hlsRef.current = null;
				}
				el.removeAttribute("src");
				setVideoLoaded(false);
			}
			setProgress(0);
		};
	}, [inViewport, video.id, video.hls_ready, hlsError]);

	const handleEnter = () => {
		if (window.matchMedia("(hover: none)").matches) return;
		isHoveredRef.current = true;
		setIsHovered(true);
		const el = videoRef.current;
		if (el && loadedRef.current) {
			// 恢复加载（离屏时已 stopLoad）
			if (hlsRef.current) hlsRef.current.startLoad();
			el.currentTime = 0;
			el.play().catch(() => {});
		}
	};

	const handleLeave = () => {
		isHoveredRef.current = false;
		setIsHovered(false);
		const el = videoRef.current;
		if (el) {
			el.pause();
			el.currentTime = 0;
			// 未悬停时停止拉流，避免后台继续缓冲
			if (hlsRef.current) hlsRef.current.stopLoad();
		}
		setProgress(0);
	};

	const handleTimeUpdate = () => {
		const el = videoRef.current;
		if (el && el.duration > 0) {
			const pct = (el.currentTime / el.duration) * 100;
			setProgress(Math.min(pct, 100));
		}
	};

	const coverSrc = `/api/video/cover/${video.id}`;

	return (
		<div
			ref={cardRef}
			className="group bg-white dark:bg-[#1f1f1f] rounded-xl shadow-sm overflow-hidden hover:shadow-lg hover:scale-[1.02] transition-all duration-200"
			onMouseEnter={handleEnter}
			onMouseLeave={handleLeave}
		>
			<Link href={`/video/${video.id}`}>
				<div className="relative aspect-video overflow-hidden bg-gray-900">
					{/* video 始终 opacity-100，浏览器合成层始终存在 */}
					<video
						ref={videoRef}
						muted
						loop
						playsInline
						preload="metadata"
						className="absolute inset-0 w-full h-full object-cover"
						onTimeUpdate={handleTimeUpdate}
					/>

					{/* 封面盖在 video 上方（z-10），hover 时消失露出视频 */}
					{!imgError && video.cover_image && (
						<Image
							src={coverSrc}
							alt={video.title}
							fill
							className={`relative z-10 object-cover ${isHovered && videoLoaded ? "opacity-0" : "opacity-100"}`}
							sizes="(max-width: 640px) calc(100vw - 2rem), (max-width: 768px) 50vw, (max-width: 1100px) 33vw, (max-width: 1280px) 25vw, (max-width: 1536px) 20vw, 17vw"
							onError={() => setImgError(true)}
							priority={priority}
							loading={priority ? "eager" : "lazy"}
						/>
					)}

					{/* 预览进度条 */}
					{isHovered && videoLoaded && (
						<div className="absolute bottom-0 left-0 right-0 h-0.5 bg-white/30 z-20">
							<div
								className="h-full bg-white transition-[width] duration-100 linear"
								style={{ width: `${progress}%` }}
							/>
						</div>
					)}

					{/* 时长标签 */}
					{(video.duration ?? 0) > 0 && (
						<div
							className={`absolute bottom-2 right-2 bg-black/70 text-white text-xs px-2 py-1 rounded z-20 ${isHovered && videoLoaded ? "opacity-0" : "opacity-100"}`}
						>
							{formatDuration?.(video.duration!) ?? "00:00"}
						</div>
					)}
				</div>
			</Link>
			<div className="px-3 py-2">
				<h3 className="mb-1 min-h-[2.25rem] text-sm font-semibold leading-snug text-gray-900 transition-colors group-hover:text-primary-600 dark:text-gray-100 dark:group-hover:text-primary-400 line-clamp-2">
					<Link href={`/video/${video.id}`}>{video.title}</Link>
				</h3>
				<p className="flex min-w-0 items-center gap-1 text-xs text-gray-400 dark:text-gray-500">
					<span className="min-w-0 truncate" title={video.author ?? undefined}>
						{video.author}
					</span>
					<span aria-hidden="true">·</span>
					<span className="shrink-0">
						{formatViews?.(video.view_count) ?? video.view_count} 次观看
					</span>
					<span aria-hidden="true">·</span>
					<time className="shrink-0" dateTime={video.created_at}>
						{video.created_at.slice(0, 10)}
					</time>
				</p>
			</div>
		</div>
	);
}

export default memo(VideoCard);
