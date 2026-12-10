#include <gtest/gtest.h>

#include "open3d_registration/open3d_registration.h"

namespace {

std::shared_ptr<open3d::pipelines::registration::Feature> MakeFeature(
    double value) {
  auto feature = std::make_shared<open3d::pipelines::registration::Feature>();
  feature->data_.resize(33, 1);
  feature->data_.setConstant(value);
  return feature;
}

}  // namespace

TEST(Open3dRegistrationCopyTest, CopiesFilterParametersToMatchingFields) {
  pcd_tools::Open3dRegistration original;
  original.neighbors = 80;
  original.std_ratio = 1.5;

  const pcd_tools::Open3dRegistration copy(original);

  EXPECT_EQ(copy.neighbors, 80);
  EXPECT_DOUBLE_EQ(copy.std_ratio, 1.5);
}

TEST(Open3dRegistrationCopyTest, CopiesFpfhFeaturesToMatchingFields) {
  pcd_tools::Open3dRegistration original;
  original.source_fpfh = MakeFeature(1.0);
  original.target_fpfh = MakeFeature(2.0);

  const pcd_tools::Open3dRegistration copy(original);

  ASSERT_NE(copy.source_fpfh, nullptr);
  ASSERT_NE(copy.target_fpfh, nullptr);
  EXPECT_NE(copy.source_fpfh.get(), original.source_fpfh.get());
  EXPECT_NE(copy.target_fpfh.get(), original.target_fpfh.get());
  EXPECT_DOUBLE_EQ(copy.source_fpfh->data_(0, 0), 1.0);
  EXPECT_DOUBLE_EQ(copy.target_fpfh->data_(0, 0), 2.0);
}
