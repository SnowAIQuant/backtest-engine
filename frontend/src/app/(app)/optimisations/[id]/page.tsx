"use client";

import { useParams } from "next/navigation";

import { OptimisationView } from "@/components/optimise/optimisation-view";

export default function OptimisationPage() {
  const params = useParams<{ id: string }>();
  return <OptimisationView id={Number(params.id)} />;
}
