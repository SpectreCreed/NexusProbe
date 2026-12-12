import type { Metadata } from "next";
import SharedReportViewer from "@/components/share/SharedReportViewer";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Shared Report — NexusProbe",
  robots: {
    index: false,
    follow: false,
  },
};

export default async function PublicSharePage({
  params,
}: {
  params: Promise<{ token: string }>;
}) {
  const { token } = await params;
  return <SharedReportViewer token={token} />;
}
