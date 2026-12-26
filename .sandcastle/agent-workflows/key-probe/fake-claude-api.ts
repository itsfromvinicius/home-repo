import * as http from "node:http";
import type { AddressInfo } from "node:net";

export type ToolCall = { name: string; input: Record<string, unknown> };
export type NextCall = (done: number) => ToolCall | undefined;

type Block = { type: string; content?: unknown };
type Message = { role: string; content: string | Block[] };

const toolResults = (messages: Message[]): string[] =>
  messages
    .flatMap(({ content }) => (typeof content === "string" ? [] : content))
    .filter(({ type }) => type === "tool_result")
    .map(({ content }) => JSON.stringify(content));

const events = (id: number, call: ToolCall | undefined): object[] => {
  const block = call
    ? { type: "tool_use", id: `toolu_${id}`, name: call.name, input: {} }
    : { type: "text", text: "" };
  const delta = call
    ? { type: "input_json_delta", partial_json: JSON.stringify(call.input) }
    : { type: "text_delta", text: "done" };
  return [
    {
      type: "message_start",
      message: {
        id: `msg_${id}`,
        type: "message",
        role: "assistant",
        model: "probe",
        content: [],
        stop_reason: null,
        stop_sequence: null,
        usage: { input_tokens: 1, output_tokens: 1 },
      },
    },
    { type: "content_block_start", index: 0, content_block: block },
    { type: "content_block_delta", index: 0, delta },
    { type: "content_block_stop", index: 0 },
    {
      type: "message_delta",
      delta: { stop_reason: call ? "tool_use" : "end_turn", stop_sequence: null },
      usage: { output_tokens: 1 },
    },
    { type: "message_stop" },
  ];
};

export const fakeClaudeApi = async (port: number, next: NextCall) => {
  let results: string[] = [];
  const server = http.createServer(async (request, response) => {
    const chunks: Buffer[] = [];
    for await (const chunk of request) chunks.push(chunk as Buffer);
    const body = JSON.parse(Buffer.concat(chunks).toString() || "{}");
    const seen = toolResults(body.messages ?? []);
    const working = Boolean(body.tools?.length);
    if (seen.length > results.length) results = seen;
    response.writeHead(200, { "content-type": "text/event-stream" });
    for (const event of events(seen.length, working ? next(seen.length) : undefined)) {
      const { type } = event as { type: string };
      response.write(`event: ${type}\ndata: ${JSON.stringify(event)}\n\n`);
    }
    response.end();
  });
  await new Promise<void>((resolve) => server.listen(port, "127.0.0.1", resolve));
  return {
    url: `http://127.0.0.1:${(server.address() as AddressInfo).port}`,
    results: () => results,
    close: () => server.close(),
  };
};
