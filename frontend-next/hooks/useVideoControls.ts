"use client";
import { type RefObject, useEffect } from "react";

/**
 * 视频播放器键盘快捷键 + 移动端手势。
 * 快捷键：空格暂停、← → 快退/快进 10s、↑↓ 音量、M 静音、F 全屏、
 * 0-9 跳转到对应进度百分比、< > 倍速 ±0.25。
 * 手势：水平滑动快进/快退。
 */
export function useVideoControls(videoRef: RefObject<HTMLVideoElement | null>) {
	// 键盘快捷键
	useEffect(() => {
		const el = videoRef.current;
		if (!el) return;
		const handleKey = (e: KeyboardEvent) => {
			const tag = (e.target as HTMLElement).tagName;
			// BUTTON/A 排除：聚焦时按空格会触发原生 click，避免与暂停播放冲突
			if (
				tag === "INPUT" ||
				tag === "TEXTAREA" ||
				tag === "SELECT" ||
				tag === "BUTTON" ||
				tag === "A"
			)
				return;
			if (e.ctrlKey || e.metaKey || e.altKey) return;
			switch (e.key) {
				case " ":
					e.preventDefault();
					el.paused ? el.play().catch(() => {}) : el.pause();
					break;
				case "ArrowLeft":
					e.preventDefault();
					el.currentTime = Math.max(0, el.currentTime - 10);
					break;
				case "ArrowRight":
					e.preventDefault();
					el.currentTime = Math.min(el.duration || 0, el.currentTime + 10);
					break;
				case "ArrowUp":
					e.preventDefault();
					el.volume = Math.min(1, el.volume + 0.1);
					break;
				case "ArrowDown":
					e.preventDefault();
					el.volume = Math.max(0, el.volume - 0.1);
					break;
				case "m":
				case "M":
					el.muted = !el.muted;
					break;
				case "f":
				case "F":
					e.preventDefault();
					if (document.fullscreenElement) document.exitFullscreen();
					else el.requestFullscreen();
					break;
				case "<":
					el.playbackRate = Math.max(0.25, el.playbackRate - 0.25);
					break;
				case ">":
					el.playbackRate = Math.min(3, el.playbackRate + 0.25);
					break;
				default:
					if (/^[0-9]$/.test(e.key) && el.duration) {
						e.preventDefault();
						const pct = {
							"0": 0,
							"1": 0.1,
							"2": 0.2,
							"3": 0.3,
							"4": 0.4,
							"5": 0.5,
							"6": 0.6,
							"7": 0.7,
							"8": 0.8,
							"9": 0.9,
						}[e.key];
						el.currentTime = (pct ?? 0) * el.duration;
					}
			}
		};
		document.addEventListener("keydown", handleKey);
		return () => document.removeEventListener("keydown", handleKey);
	}, [videoRef]);

	// 移动端手势
	useEffect(() => {
		const el = videoRef.current;
		if (!el) return;
		let sx = 0;
		let sy = 0;
		const onTouchStart = (e: TouchEvent) => {
			sx = e.touches[0].clientX;
			sy = e.touches[0].clientY;
		};
		const onTouchEnd = (e: TouchEvent) => {
			const mx = e.changedTouches[0].clientX - sx;
			const my = e.changedTouches[0].clientY - sy;
			const absX = Math.abs(mx);
			const absY = Math.abs(my);
			if (absX < 30 && absY < 30) return;
			if (absX > absY) {
				if (mx > 0)
					el.currentTime = Math.min(el.duration || 0, el.currentTime + 10);
				else el.currentTime = Math.max(0, el.currentTime - 10);
			}
		};
		el.addEventListener("touchstart", onTouchStart, { passive: true });
		el.addEventListener("touchend", onTouchEnd, { passive: true });
		return () => {
			el.removeEventListener("touchstart", onTouchStart);
			el.removeEventListener("touchend", onTouchEnd);
		};
	}, [videoRef]);
}
