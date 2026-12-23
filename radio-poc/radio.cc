// SPDX-FileCopyrightText: 2026 Bhaskar Krishnamachari, ANRG USC
// SPDX-License-Identifier: GPL-2.0-only

// ESP-NOW v1 action-frame experiment, ns-3.44. All times in the host stream are microseconds.
#include "ns3/core-module.h"
#include "ns3/network-module.h"
#include "ns3/mobility-module.h"
#include "ns3/wifi-module.h"
#include <iostream>
#include <vector>
#include <sstream>
#include <iomanip>
#include "ns3/flow-id-tag.h"
using namespace ns3;
#include "placement.h"
using Bytes = std::vector<uint8_t>;
static std::vector<Mac48Address> addresses;
static int RequestId(Ptr<const Packet> p) {
    FlowIdTag tag;
    if (p->PeekPacketTag(tag)) return tag.GetFlowId();
    Bytes b(p->GetSize());
    p->CopyData(b.data(), b.size());
    if (b.size()<19 || b[0]!=127 || b[1]!=0x18 || b[2]!=0xfe || b[3]!=0x34 ||
        b[8]!=221 || b[9]+10u!=b.size() || b[10]!=0x18 || b[11]!=0xfe ||
        b[12]!=0x34 || b[13]!=4 || b[14]!=1) return -1;
    return int(b[15])*16777216 + int(b[16])*65536 + int(b[17])*256 + b[18];
}
static void TraceEvent(unsigned node, const char* what, int id) {
    if (id>=0) std::cout << Simulator::Now().GetMicroSeconds() << ',' << node << ',' << what << ',' << id << '\n';
}
class RadioMac : public AdhocWifiMac {
  public:
    static TypeId GetTypeId() {
        static TypeId t=TypeId("ns3::RadioPocMac").SetParent<AdhocWifiMac>().AddConstructor<RadioMac>();
        return t;
    }
    unsigned node=0;
    void SendAction(Mac48Address to, int id, unsigned size) {
        Bytes b={127,0x18,0xfe,0x34,0,0,0,0,221,uint8_t(5+size),0x18,0xfe,0x34,4,1};
        // Deterministic fixture nonce and application sequence, big endian.
        for (int shift : {24,16,8,0}) b.push_back(uint8_t(id>>shift));
        std::copy(b.begin()+15,b.begin()+19,b.begin()+4);
        b.resize(15+size,0x5a);
        QueueBody(to,id,b);
    }
    void QueueBody(Mac48Address to, int id, const Bytes& b) {
        WifiMacHeader h;
        h.SetType(WIFI_MAC_MGT_ACTION);
        h.SetAddr1(to); h.SetAddr2(GetAddress()); h.SetAddr3(Mac48Address::GetBroadcast());
        h.SetDsNotFrom(); h.SetDsNotTo();
        TraceEvent(node,"request",id);
        auto packet=Create<Packet>(b.data(),b.size());
        packet->AddPacketTag(FlowIdTag(id));
        GetTxop()->Queue(Create<WifiMpdu>(packet,h));
    }
  private:
    void Receive(Ptr<const WifiMpdu> m,uint8_t) override {
        if(m->GetHeader().IsAction()) TraceEvent(node,"rx",RequestId(m->GetPacket()));
    }
};
static void Ack(unsigned n,Ptr<const WifiMpdu> m) {TraceEvent(n,"acked",RequestId(m->GetPacket()));}
static void Drop(unsigned n,WifiMacDropReason,Ptr<const WifiMpdu> m) {TraceEvent(n,"failed",RequestId(m->GetPacket()));}
static void Air(unsigned n,bool end,Ptr<const Packet> p) {
    auto copy=p->Copy(); WifiMacHeader h;
    if(!copy->RemoveHeader(h) || !h.IsAction()) return;
    // PHY trace includes FCS.
    if(copy->GetSize()>=4) copy->RemoveAtEnd(4);
    if(!end || h.GetAddr1().IsGroup()) TraceEvent(n,end?"broadcast_done":"attempt",RequestId(copy));
}
static void Start(unsigned n,Ptr<const Packet> p,double) {Air(n,false,p);}
static void End(unsigned n,Ptr<const Packet> p) {Air(n,true,p);}
// Optional controlled fault applied to received MAC acknowledgments only.
class LoseAck : public ErrorModel {
  private:
    bool once=false, consumed=false;
  public:
    explicit LoseAck(bool firstOnly=false):once(firstOnly) {}
  private:
    bool DoCorrupt(Ptr<Packet> packet) override {
        // ns-3.44 supplies only the MPDU body. With this non-QoS action-only
        // workload (no RTS/CTS), the only zero-body reception is a MAC ACK.
        if (packet->GetSize()!=0 || (once && consumed)) return false;
        consumed=true;
        return true;
    }
    void DoReset() override {}
};
int main(int argc,char** argv){
    bool live=argc>1 && std::string(argv[1])=="--live";
    unsigned seed,n; uint64_t stop;
    if(!(std::cin>>seed>>n>>stop) || n<2 || n>256) return 2;
    RngSeedManager::SetSeed(seed);
    NodeContainer nodes; nodes.Create(n);
    MobilityHelper mobility; mobility.SetMobilityModel("ns3::ConstantPositionMobilityModel"); mobility.Install(nodes);
    int firstOption = live ? 2 : 1;
    bool placement = argc > firstOption && std::string(argv[firstOption]) == "--placement";
    double txPower = 16, preamble = -82;
    Ptr<PropagationLossModel> loss;
    if (placement) {
        ++firstOption;
        double exponent, reference, shadow, sigma, tauMs, stepMs;
        if (!(std::cin >> txPower >> exponent >> reference >> shadow >> sigma >> tauMs >> stepMs >> preamble)
            || tauMs <= 0 || stepMs < 0.001 || shadow < 0 || sigma < 0) return 2;
        auto model = CreateObject<PlacementLoss>();
        model->stepUs = std::llround(stepMs * 1000);
        model->sigma = sigma;
        // Stationary Gaussian AR(1) with exponential correlation on the time grid.
        // The innovation variance keeps Var(fading) equal to sigma squared.
        model->rho = std::exp(-model->stepUs / (1000.0 * tauMs));
        model->innovation = sigma * std::sqrt(1 - model->rho * model->rho);
        for (unsigned i = 0; i < n; ++i) {
            Vector p;
            if (!(std::cin >> p.x >> p.y >> p.z)) return 2;
            auto a = nodes.Get(i)->GetObject<MobilityModel>();
            a->SetPosition(p);
            for (unsigned j = 0; j < i; ++j) {
                auto b = nodes.Get(j)->GetObject<MobilityModel>();
                // ITU-R P.1238-12, Annex 1, Sec. 3.1, Eq. (1), with a 1 m AESOP clamp.
                // reference already includes the fitted frequency term (placement.py).
                double d = std::max(1.0, a->GetDistanceFrom(b));
                // Preserve legacy streams through Z. Give larger rows a disjoint range.
                const unsigned pairIndex = (i < 26 ? 26 : 256) * i + j;
                model->Add(a, b, 20000 + 2 * pairIndex,
                           reference + 10 * exponent * std::log10(d), shadow);
            }
        }
        loss = model;
    } else {
        auto matrix = CreateObject<MatrixPropagationLossModel>();
        for(unsigned i=0;i<n;i++) for(unsigned j=0;j<n;j++) {
            double db; if(!(std::cin>>db)) return 2;
            if(i!=j) matrix->SetLoss(nodes.Get(i)->GetObject<MobilityModel>(),nodes.Get(j)->GetObject<MobilityModel>(),db,false);
        }
        loss = matrix;
    }
    // ns-3.44 evaluates CalcRxPower per transmission and receiving PHY.
    // https://github.com/nsnam/ns-3-dev-git/blob/ns-3.44/src/wifi/model/yans-wifi-channel.cc
    auto channel=CreateObject<YansWifiChannel>(); channel->SetPropagationLossModel(loss);
    channel->SetPropagationDelayModel(CreateObject<ConstantSpeedPropagationDelayModel>());
    YansWifiPhyHelper phy; phy.SetChannel(channel);
    phy.Set("TxPowerStart",DoubleValue(txPower)); phy.Set("TxPowerEnd",DoubleValue(txPower));
    // MinimumRssi is one of the ns-3.44 preamble checks.
    // https://github.com/nsnam/ns-3-dev-git/blob/ns-3.44/src/wifi/model/threshold-preamble-detection-model.cc
    if (placement)
        phy.SetPreambleDetectionModel("ns3::ThresholdPreambleDetectionModel",
                                      "MinimumRssi", DoubleValue(preamble));
    // ESP-IDF v5.2 documents the default ESP-NOW rate in Frame Format.
    // https://docs.espressif.com/projects/esp-idf/en/v5.2/esp32c3/api-reference/network/esp_now.html#frame-format
    // ns-3.44 defaults this DSSS configuration to channel 1.
    // https://github.com/nsnam/ns-3-dev-git/blob/ns-3.44/src/wifi/model/wifi-phy-operating-channel.cc
    WifiHelper wifi; wifi.SetStandard(WIFI_STANDARD_80211b);
    wifi.SetRemoteStationManager("ns3::ConstantRateWifiManager","DataMode",StringValue("DsssRate1Mbps"),
                                 "ControlMode",StringValue("DsssRate1Mbps"),"NonUnicastMode",StringValue("DsssRate1Mbps"));
    WifiMacHelper mac; RadioMac::GetTypeId(); mac.SetType("ns3::RadioPocMac");
    auto devices=wifi.Install(phy,mac,nodes);
    wifi.AssignStreams(devices,1);
    std::vector<Ptr<RadioMac>> macs;
    for(unsigned i=0;i<n;i++) {
        auto dev=DynamicCast<WifiNetDevice>(devices.Get(i)); auto m=DynamicCast<RadioMac>(dev->GetMac());
        for (int j=firstOption; live && j<argc; j++) {
            const std::string option(argv[j]);
            if (option=="--one-attempt") m->SetFrameRetryLimit(1);
            else if (option=="--lose-ack" || option=="--lose-first-ack")
                dev->GetPhy()->SetPostReceptionErrorModel(CreateObject<LoseAck>(option=="--lose-first-ack"));
            else return 2;
        }
        m->node=i; macs.push_back(m); addresses.push_back(m->GetAddress());
        m->TraceConnectWithoutContext("AckedMpdu",MakeBoundCallback(&Ack,i));
        m->TraceConnectWithoutContext("DroppedMpdu",MakeBoundCallback(&Drop,i));
        dev->GetPhy()->TraceConnectWithoutContext("PhyTxBegin",MakeBoundCallback(&Start,i));
        dev->GetPhy()->TraceConnectWithoutContext("PhyTxEnd",MakeBoundCallback(&End,i));
    }
    std::vector<unsigned> retryDepth(n,0);
    auto retrySlots=CreateObject<UniformRandomVariable>();
    retrySlots->SetStream(10000);
    uint64_t at; int from,to,id; unsigned size;
    std::cout<<"time_us,node,event,request_id\n";
    if (live) {
        std::string command;
        std::cout<<"READY"<<std::endl;
        while (std::cin>>command) {
            if (command=="until") {
                if (!(std::cin>>at) || at<=uint64_t(Simulator::Now().GetMicroSeconds())) return 2;
                Simulator::Stop(MicroSeconds(at)-Simulator::Now());
                Simulator::Run();
                std::cout<<"DONE"<<std::endl;
            } else if (command=="frame" || command=="retry") {
                std::string hex;
                if (!(std::cin>>from>>to>>id>>hex) || from<0 || unsigned(from)>=n ||
                    to< -1 || to>=int(n) || id<=0 || hex.size()%2 || hex.size()>4096 ||
                    hex.find_first_not_of("0123456789abcdefABCDEF")!=std::string::npos) return 2;
                Bytes body;
                for (size_t j=0; j<hex.size(); j+=2)
                    body.push_back(static_cast<uint8_t>(std::stoul(hex.substr(j,2),nullptr,16)));
                auto dest=to<0?Mac48Address::GetBroadcast():addresses[to];
                auto txop=macs[from]->GetTxop();
                if (command=="retry") {
                    auto& depth=retryDepth[from];
                    depth=std::min(depth+1,15u);
                    unsigned cw=std::min(((txop->GetMinCw(0)+1)<<depth)-1,txop->GetMaxCw(0));
                    auto slots=retrySlots->GetInteger(0,cw);
                    txop->StartBackoffNow(slots,0);
                    TraceEvent(from,"retry_backoff",id);
                } else retryDepth[from]=0;
                macs[from]->QueueBody(dest,id,body);
            } else return 2;
        }
        Simulator::Destroy();
        return 0;
    }
    while(std::cin>>at>>from>>to>>id>>size){
        if(from<0 || unsigned(from)>=n || to< -1 || to>=int(n) || id<0 || size<4 || size>250 || at>=stop) return 2;
        Simulator::Schedule(MicroSeconds(at),&RadioMac::SendAction,macs[from],
                            to<0?Mac48Address::GetBroadcast():addresses[to],id,size);
    }
    if(!std::cin.eof()) return 2;
    Simulator::Stop(MicroSeconds(stop)); Simulator::Run(); Simulator::Destroy();
}
