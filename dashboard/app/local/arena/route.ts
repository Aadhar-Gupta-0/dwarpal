// Serves the measured result files written by arena/metrics.py and the agents.
// The scoreboard shows only what is in these files; a missing file means
// "not measured yet", never a default number.
import { existsSync, readFileSync } from "fs";
import path from "path";
import { NextResponse } from "next/server";

export const dynamic = "force-dynamic";

function read(...parts: string[]) {
  const file = path.join(process.cwd(), "..", ...parts);
  if (!existsSync(file)) return null;
  try {
    return JSON.parse(readFileSync(file, "utf-8"));
  } catch {
    return null;
  }
}

export async function GET() {
  const protectedRun = read("agent", "results", "protected_run.json");
  if (protectedRun) delete protectedRun.transcripts;
  return NextResponse.json({
    arena: read("arena", "results", "latest.json"),
    baseline: read("agent", "results", "baseline_runs.json"),
    protected: protectedRun,
  });
}
