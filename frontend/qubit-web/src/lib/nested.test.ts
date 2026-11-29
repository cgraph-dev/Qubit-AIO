import { expect, it } from "vitest";
import { getNestedValue, setNestedValue } from "./nested";

it("edits literal resource attribute keys without changing neighboring labels", () => {
  const config = {
    monitoring: {
      gateway_health_export: {
        resource_attributes: {
          "deployment.environment.name": "production",
          "service.name": "qubit-gateway",
        },
      },
    },
  };
  const path = "monitoring.gateway_health_export.resource_attributes.deployment.environment.name";
  expect(getNestedValue(config, path)).toBe("production");
  const updated = setNestedValue(config, path, "staging");
  expect(getNestedValue(updated, path)).toBe("staging");
  expect(getNestedValue(config, path)).toBe("production");
  expect(updated).toEqual({
    monitoring: {
      gateway_health_export: {
        resource_attributes: {
          "deployment.environment.name": "staging",
          "service.name": "qubit-gateway",
        },
      },
    },
  });
});
