import type { ButtonHTMLAttributes } from "react";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "text";
};

// primary: ink pill, one per view. secondary: outline pill. text: underlined.
export function Button({ variant = "secondary", className = "", type = "button", ...rest }: Props) {
  return <button type={type} className={`btn btn-${variant} ${className}`} {...rest} />;
}
