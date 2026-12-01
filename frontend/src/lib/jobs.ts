// The jobs page: its address, and how a job's state is worded.
import type { components } from "@/lib/api/schema";
import { pageNumber, type SearchParams, uuid } from "@/lib/params";

export type Job = components["schemas"]["JobRead"];
export type JobPage = components["schemas"]["Page_JobRead_"];

export const JOBS_PER_PAGE = 20;

export const EXTRACTION: Record<Job["extraction_status"], string> = {
  pending: "Not processed yet",
  extracted: "Details extracted",
  extraction_failed: "Could not read this post",
  not_a_job: "Not a job post",
};

export interface JobFilters {
  source?: string;
  page: number;
}

export function parseJobFilters(params: SearchParams): JobFilters {
  return { source: uuid(params.source), page: pageNumber(params.page) };
}

export function jobsAddress({ source, page }: JobFilters): string {
  const query = new URLSearchParams();
  if (source) query.set("source", source);
  if (page > 1) query.set("page", String(page));
  const text = query.toString();
  return text ? `/jobs?${text}` : "/jobs";
}

export function jobsPath({ source, page }: JobFilters): `/api/v1/${string}` {
  const query = new URLSearchParams({
    limit: String(JOBS_PER_PAGE),
    offset: String((page - 1) * JOBS_PER_PAGE),
  });
  if (source) query.set("source_id", source);
  return `/api/v1/jobs?${query}`;
}
