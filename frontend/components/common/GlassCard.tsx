import * as React from "react";
import { cn } from "@/lib/utils";

type GlassCardProps = React.HTMLAttributes<HTMLDivElement> & {
  hover?: boolean;
};

/**
 * GlassCard — reusable glassmorphism panel with optional hover lift/glow.
 */
export default function GlassCard({ className, hover = false, children, ...props }: GlassCardProps) {
  return (
    <div
      className={cn("glass-card rounded-2xl", hover && "glass-hover", className)}
      {...props}
    >
      {children}
    </div>
  );
}
