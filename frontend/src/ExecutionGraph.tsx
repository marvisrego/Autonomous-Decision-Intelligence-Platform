import {
  Background,
  Controls,
  ReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";

export default function ExecutionGraph({
  nodes,
  edges,
}: {
  nodes: Node[];
  edges: Edge[];
}) {
  return (
    <ReactFlow nodes={nodes} edges={edges} fitView nodesDraggable={false}>
      <Background />
      <Controls showInteractive={false} />
    </ReactFlow>
  );
}
