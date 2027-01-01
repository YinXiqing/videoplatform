const authPaths = new Set([
	"/login",
	"/register",
	"/forgot-password",
	"/reset-password",
]);

export const isAuthPath = (pathname: string) => authPaths.has(pathname);

export const hasMobileNavigation = (pathname: string) =>
	!isAuthPath(pathname) &&
	!pathname.startsWith("/admin") &&
	!pathname.startsWith("/video/");
