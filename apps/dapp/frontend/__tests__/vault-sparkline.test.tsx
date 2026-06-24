import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import {
  VaultSparkline,
  TREND_COLORS,
} from "@/components/vault/VaultSparkline";

describe("VaultSparkline", () => {
  it("uptrend renders green", () => {
    const { container } = render(
      <VaultSparkline
        points={[
          { timestamp: "2024-01-01", apy: 7.2 },
          { timestamp: "2024-01-07", apy: 8.5 },
        ]}
      />,
    );

    const polyline = container.querySelector("polyline");
    expect(polyline).toHaveAttribute("stroke", TREND_COLORS.up);
    expect(
      screen.getByRole("img", {
        name: /apy over last 7 days: trending up from 7\.2% to 8\.5%/i,
      }),
    ).toBeInTheDocument();
  });

  it("downtrend renders red", () => {
    const { container } = render(
      <VaultSparkline
        points={[
          { timestamp: "2024-01-01", apy: 8.5 },
          { timestamp: "2024-01-07", apy: 6.0 },
        ]}
      />,
    );

    const polyline = container.querySelector("polyline");
    expect(polyline).toHaveAttribute("stroke", TREND_COLORS.down);
    expect(
      screen.getByRole("img", {
        name: /apy over last 7 days: trending down from 8\.5% to 6\.0%/i,
      }),
    ).toBeInTheDocument();
  });

  it("empty points renders null", () => {
    const { container } = render(<VaultSparkline points={[]} />);
    expect(container.firstChild).toBeNull();
  });

  it("undefined points renders null", () => {
    const { container } = render(<VaultSparkline />);
    expect(container.firstChild).toBeNull();
  });
});
