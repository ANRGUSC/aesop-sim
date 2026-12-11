// SPDX-License-Identifier: GPL-2.0-only
// Reciprocal loss for fixed node pairs. Independent RNG streams allow lazy
// updates on a physical-time grid without coupling fading to traffic load.
class PlacementLoss : public PropagationLossModel {
public:
    struct Link {
        double mean, fluctuation;
        uint64_t bin;
        Ptr<NormalRandomVariable> temporal;
    };
    double sigma, rho, innovation;
    int64_t stepUs;
    void Add(Ptr<MobilityModel> a, Ptr<MobilityModel> b, unsigned stream,
             double mean, double shadowSigma) {
        auto shadow = CreateObject<NormalRandomVariable>();
        auto temporal = CreateObject<NormalRandomVariable>();
        shadow->SetStream(stream);
        temporal->SetStream(stream + 1);
        auto key = std::minmax(a, b);
        links.emplace(key, Link{mean + shadowSigma * shadow->GetValue(),
                               sigma * temporal->GetValue(), 0, temporal});
    }
private:
    mutable std::map<std::pair<Ptr<MobilityModel>, Ptr<MobilityModel>>, Link> links;
    double DoCalcRxPower(double tx, Ptr<MobilityModel> a, Ptr<MobilityModel> b) const override {
        auto& link = links.at(std::minmax(a, b));
        const auto bin = uint64_t(Simulator::Now().GetMicroSeconds() / stepUs);
        while (sigma > 0 && link.bin < bin) {
            link.fluctuation = rho * link.fluctuation + innovation * link.temporal->GetValue();
            ++link.bin;
        }
        return tx - link.mean - link.fluctuation;
    }
    int64_t DoAssignStreams(int64_t) override { return 0; }
};
