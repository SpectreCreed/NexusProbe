"use client";

import dynamic from "next/dynamic";
import { Card, CardContent } from "@/components/ui/card";

const GeoInfraMapInner = dynamic(
  () => import("@/components/viz/GeoInfraMapInner"),
  {
    ssr: false,
    loading: () => (
      <Card className="border-white/10 bg-white/[0.02]">
        <CardContent className="py-12 text-center text-sm text-muted-foreground">
          Loading interactive map...
        </CardContent>
      </Card>
    ),
  }
);

export default function GeoInfraMap({
  searchId,
  caseId,
}: {
  searchId?: string;
  caseId?: string;
}) {
  return <GeoInfraMapInner searchId={searchId} caseId={caseId} />;
}
