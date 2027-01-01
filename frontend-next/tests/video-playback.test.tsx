import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useVideoPlayback } from "@/hooks/useVideoPlayback";

const mocks = vi.hoisted(() => ({
	get: vi.fn(),
	post: vi.fn(),
	user: null as { id: number } | null,
}));

vi.mock("@/contexts/AuthContext", () => ({
	useAuth: () => ({ user: mocks.user }),
}));

vi.mock("@/lib/api", () => ({
	default: { get: mocks.get, post: mocks.post },
}));

function PlaybackHarness() {
	const { videoRef, resumePosition, continueFromSaved, startOver } =
		useVideoPlayback(42);
	return (
		<>
			<video ref={videoRef} data-testid="player">
				<track
					kind="captions"
					src="data:text/vtt,WEBVTT"
					srcLang="en"
					label="Test captions"
				/>
			</video>
			<output data-testid="resume-position">{resumePosition ?? ""}</output>
			<button type="button" onClick={continueFromSaved}>
				继续播放
			</button>
			<button type="button" onClick={startOver}>
				从头播放
			</button>
		</>
	);
}

describe("useVideoPlayback resume prompt", () => {
	beforeEach(() => {
		vi.clearAllMocks();
		localStorage.clear();
		window.history.replaceState({}, "", "/");
		mocks.user = null;
		mocks.get.mockImplementation(async (path: string) => {
			if (path === "/video/stream/42") {
				return {
					data: { is_hls: false, video_url: "https://media.test/video.mp4" },
				};
			}
			if (path === "/video/progress/42") {
				return { data: { progress_seconds: 0 } };
			}
			throw new Error(`Unexpected GET ${path}`);
		});
		mocks.post.mockResolvedValue({ data: { ok: true } });
		vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue();
		vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
	});

	it("asks before resuming local progress, then seeks and plays on choice", async () => {
		localStorage.setItem("vp_42", "30");
		render(<PlaybackHarness />);
		const player = screen.getByTestId("player") as HTMLVideoElement;

		await waitFor(() =>
			expect(player.src).toBe("https://media.test/video.mp4"),
		);
		Object.defineProperty(player, "duration", {
			configurable: true,
			value: 120,
		});
		fireEvent.loadedMetadata(player);

		await waitFor(() =>
			expect(screen.getByTestId("resume-position").textContent).toBe("30"),
		);
		expect(player.currentTime).not.toBe(30);
		expect(HTMLMediaElement.prototype.play).not.toHaveBeenCalled();

		fireEvent.click(screen.getByRole("button", { name: "继续播放" }));
		expect(player.currentTime).toBe(30);
		expect(HTMLMediaElement.prototype.play).toHaveBeenCalledOnce();
	});

	it("uses server progress and clears it when the user starts over", async () => {
		mocks.user = { id: 7 };
		mocks.get.mockImplementation(async (path: string) => {
			if (path === "/video/stream/42") {
				return {
					data: { is_hls: false, video_url: "https://media.test/video.mp4" },
				};
			}
			if (path === "/video/progress/42") {
				return { data: { progress_seconds: 45 } };
			}
			throw new Error(`Unexpected GET ${path}`);
		});
		localStorage.setItem("vp_42", "30");
		render(<PlaybackHarness />);
		const player = screen.getByTestId("player") as HTMLVideoElement;

		await waitFor(() =>
			expect(player.src).toBe("https://media.test/video.mp4"),
		);
		Object.defineProperty(player, "duration", {
			configurable: true,
			value: 120,
		});
		fireEvent.loadedMetadata(player);
		await waitFor(() =>
			expect(screen.getByTestId("resume-position").textContent).toBe("45"),
		);

		fireEvent.click(screen.getByRole("button", { name: "从头播放" }));
		await waitFor(() =>
			expect(mocks.post).toHaveBeenCalledWith("/video/progress/42", {
				progress_seconds: 0,
			}),
		);
		expect(localStorage.getItem("vp_42")).toBeNull();
		expect(screen.getByTestId("resume-position").textContent).toBe("");
		expect(player.currentTime).toBe(0);
		expect(HTMLMediaElement.prototype.play).toHaveBeenCalledOnce();
	});

	it("does not prompt when saved progress is within ten seconds of the end", async () => {
		localStorage.setItem("vp_42", "115");
		render(<PlaybackHarness />);
		const player = screen.getByTestId("player") as HTMLVideoElement;

		await waitFor(() =>
			expect(player.src).toBe("https://media.test/video.mp4"),
		);
		Object.defineProperty(player, "duration", {
			configurable: true,
			value: 120,
		});
		fireEvent.loadedMetadata(player);

		await waitFor(() =>
			expect(screen.getByTestId("resume-position").textContent).toBe(""),
		);
		expect(HTMLMediaElement.prototype.play).toHaveBeenCalledOnce();
	});

	it("automatically resumes when explicitly opened from watch history", async () => {
		localStorage.setItem("vp_42", "25");
		window.history.replaceState({}, "", "/video/42?resume=1");
		render(<PlaybackHarness />);
		const player = screen.getByTestId("player") as HTMLVideoElement;

		await waitFor(() =>
			expect(player.src).toBe("https://media.test/video.mp4"),
		);
		Object.defineProperty(player, "duration", {
			configurable: true,
			value: 120,
		});
		fireEvent.loadedMetadata(player);

		await waitFor(() => expect(player.currentTime).toBe(25));
		expect(screen.getByTestId("resume-position").textContent).toBe("");
		expect(HTMLMediaElement.prototype.play).toHaveBeenCalledOnce();
	});
});
