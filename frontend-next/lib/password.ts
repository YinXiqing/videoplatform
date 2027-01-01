export function validatePassword(password: string): string | null {
	if (password.length < 8) return "密码至少需要 8 个字符";
	if (!/[a-zA-Z]/.test(password) || !/\d/.test(password)) {
		return "密码必须包含字母和数字";
	}
	return null;
}
