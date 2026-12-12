"use client";

import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeSanitize from "rehype-sanitize";
import { apiFetch } from "@/lib/api";
import type { CaseNote } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Plus, Pin, Trash2, Save, Eye, Edit3 } from "lucide-react";
import { toast } from "sonner";

export default function CaseNotesEditor({
  caseId,
  notes,
  onNotesChange,
}: {
  caseId: string;
  notes: CaseNote[];
  onNotesChange: (next: CaseNote[]) => void;
}) {
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [mode, setMode] = useState<"write" | "preview">("write");
  const [saving, setSaving] = useState(false);

  const handleCreate = async () => {
    if (!content.trim() && !title.trim()) {
      toast.error("Enter a note title or content.");
      return;
    }
    setSaving(true);
    try {
      const res = await apiFetch(`/api/v1/cases/${caseId}/notes`, {
        method: "POST",
        body: JSON.stringify({
          title: title.trim() || "Analyst Note",
          content,
          pinned: false,
        }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Failed to save note");
      onNotesChange([json.note, ...notes]);
      setTitle("");
      setContent("");
      toast.success("Note saved.");
    } catch (err: any) {
      toast.error(err.message || "Could not save note");
    } finally {
      setSaving(false);
    }
  };

  const handleTogglePin = async (note: CaseNote) => {
    try {
      const res = await apiFetch(`/api/v1/cases/${caseId}/notes/${note.id}`, {
        method: "PATCH",
        body: JSON.stringify({ pinned: !note.pinned }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error("Failed");
      onNotesChange(notes.map((n) => (n.id === note.id ? json.note : n)));
    } catch {
      toast.error("Could not update note.");
    }
  };

  const handleDelete = async (noteId: string) => {
    try {
      const res = await apiFetch(`/api/v1/cases/${caseId}/notes/${noteId}`, {
        method: "DELETE",
      });
      if (!res.ok) throw new Error("Failed");
      onNotesChange(notes.filter((n) => n.id !== noteId));
      toast.success("Note deleted.");
    } catch {
      toast.error("Could not delete note.");
    }
  };

  return (
    <div className="space-y-6">
      {/* Composer */}
      <Card className="border-white/10 bg-white/[0.02]">
        <CardContent className="p-4 space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <Input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Note title (e.g. Infrastructure Pivot Observations)"
              className="h-9 text-xs bg-slate-950/60 border-white/10 sm:max-w-sm"
            />
            <div className="inline-flex rounded-lg border border-white/10 p-0.5 bg-slate-950/60 self-start">
              <button
                type="button"
                onClick={() => setMode("write")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium ${
                  mode === "write" ? "bg-indigo-500/25 text-indigo-200" : "text-muted-foreground"
                }`}
              >
                <Edit3 className="w-3 h-3" /> Write
              </button>
              <button
                type="button"
                onClick={() => setMode("preview")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-xs font-medium ${
                  mode === "preview" ? "bg-indigo-500/25 text-indigo-200" : "text-muted-foreground"
                }`}
              >
                <Eye className="w-3 h-3" /> Preview
              </button>
            </div>
          </div>

          {mode === "write" ? (
            <textarea
              value={content}
              onChange={(e) => setContent(e.target.value)}
              rows={5}
              placeholder="Write Markdown notes (supports tables, lists, code blocks; sanitized against XSS)..."
              className="w-full rounded-lg border border-white/10 bg-slate-950/60 p-3 text-xs text-slate-100 outline-none focus:border-indigo-500/50 font-mono"
            />
          ) : (
            <div className="min-h-[120px] rounded-lg border border-white/10 bg-slate-950/40 p-3 prose prose-invert prose-sm max-w-none text-xs">
              {content.trim() ? (
                <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeSanitize]}>
                  {content}
                </ReactMarkdown>
              ) : (
                <p className="text-muted-foreground">Nothing to preview yet.</p>
              )}
            </div>
          )}

          <div className="flex justify-end">
            <Button
              size="sm"
              onClick={handleCreate}
              disabled={saving}
              className="bg-indigo-600 hover:bg-indigo-500 text-white text-xs"
            >
              {saving ? <Save className="w-3.5 h-3.5 mr-1.5" /> : <Plus className="w-3.5 h-3.5 mr-1.5" />}
              Add Note
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Notes List */}
      {notes.length === 0 ? (
        <p className="text-sm text-muted-foreground text-center py-6">
          No analyst notes yet.
        </p>
      ) : (
        <div className="space-y-3">
          {notes.map((n) => (
            <Card key={n.id} className="border-white/10 bg-white/[0.02]">
              <CardContent className="p-4 space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <h4 className="text-sm font-semibold text-slate-100">{n.title}</h4>
                    {n.pinned && (
                      <Badge className="bg-amber-500/15 text-amber-300 border-amber-500/30 border text-[10px]">
                        Pinned
                      </Badge>
                    )}
                  </div>
                  <div className="flex items-center gap-1">
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => handleTogglePin(n)}
                      className="h-7 px-2 text-xs text-muted-foreground hover:text-amber-300"
                    >
                      <Pin className="w-3.5 h-3.5" />
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => handleDelete(n.id)}
                      className="h-7 px-2 text-xs text-muted-foreground hover:text-red-400"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </Button>
                  </div>
                </div>
                <div className="prose prose-invert prose-sm max-w-none text-xs text-slate-300">
                  <ReactMarkdown remarkPlugins={[remarkGfm]} rehypePlugins={[rehypeSanitize]}>
                    {n.content}
                  </ReactMarkdown>
                </div>
                <p className="text-[10px] text-muted-foreground font-mono">
                  Updated {new Date(n.updated_at).toLocaleString()}
                </p>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
